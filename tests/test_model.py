"""Unit tests for the Python port on its own (companion/hacek/model.py).

These need no Node: they pin down what the model does with the sample files,
odd encodings, Czech alphabetical order, grammar notes, deck checks, marking,
the review queue, leeches and the exports. tests/test_agreement.py separately
proves that the browser model does the same.
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'companion'))

from hacek import model as M  # noqa: E402

TODAY = '2026-12-11'
TOMORROW = '2026-12-12'
SAMPLES = ['quizlet-czech-lessons.txt', 'pleco-hsk1.txt', 'google-translate-saved.csv', 'slovicka-excel.csv',
           'notebook-paste.txt', 'anki-notes-export.txt', 'messy-vocab-tracker.csv']


def import_samples():
    project, reports = M.empty_project(TODAY), {}
    for name in SAMPLES:
        dec = M.decode_bytes((ROOT / 'samples' / name).read_bytes())
        reports[name] = M.import_text(project, name, dec['text'], {'today': TODAY, 'encoding': dec['encoding']})['report']
    return project, reports


def card(id_, term, meaning, lang='cs', reading='', tags=None, **extra):
    c = {'id': id_, 'lang': lang, 'term': term, 'reading': reading, 'meaning': meaning, 'notes': '', 'tags': tags or [],
         'source': 'test', 'line': 1, 'added': TODAY}
    c.update(extra)
    return c


def deck(*cards):
    project = M.empty_project(TODAY)
    project['cards'] = list(cards)
    return project


class JavaScriptCompatibilityTest(unittest.TestCase):
    def test_math_round_sends_halves_up(self):
        self.assertEqual([M.js_round(x) for x in (2.5, -2.5, 3.5, 0.49999999999999994, -0.6)], [3, -2, 4, 0, -1])

    def test_lengths_and_slices_count_utf16_units(self):
        self.assertEqual(M.js_len('ř😀'), 3)
        self.assertEqual(M.js_slice('😀abc', 0, 1), '\ud83d')
        self.assertEqual(M.js_slice('abcdef', -2), 'ef')

    def test_regexes_use_javascript_meanings(self):
        self.assertEqual(M.squash('﻿ a\x1cb　'), 'a\x1cb')  # JS \s has U+FEFF but not U+001C
        self.assertIsNone(M.jsre('a$').search('a\n'))  # $ is the very end
        self.assertIsNotNone(M.jsre('^b', 'm').search('a\rb'))  # m flag: \r ends a line too
        self.assertIsNotNone(M.jsre(r'\bx').search('éx'))  # \b is ASCII only
        self.assertIsNone(M.jsre('[a-z]', 'i').search('K'))  # no Kelvin sign for k

    def test_numbers_print_like_javascript(self):
        self.assertEqual([M.js_str(x) for x in (10.0, 1e-7, 1.5e21, 0.1 + 0.2, None, True)],
                         ['10', '1e-7', '1.5e+21', '0.30000000000000004', 'null', 'true'])


class DecodingTest(unittest.TestCase):
    def test_windows_1250_spreadsheet(self):
        dec = M.decode_bytes((ROOT / 'samples' / 'slovicka-excel.csv').read_bytes())
        self.assertEqual(dec['encoding'], 'Windows-1250 (Central European)')
        self.assertTrue(dec['text'].startswith('Česky;Anglicky;Lekce;Poznámka\r\n'))
        self.assertIn('řidič;driver', dec['text'])

    def test_code_page_gaps_become_c1_controls_like_a_browser(self):
        self.assertEqual(M.decode_bytes(b'k\xf8\xed\x9e \x81')['text'], 'kříž \x81')
        # 0x83 and 0x88 are gaps in Windows-1250 but letters in Windows-1252, so 1252 wins here.
        dec = M.decode_bytes(b'5 \x83 \x88')
        self.assertEqual((dec['encoding'], dec['text']), ('Windows-1252 (Western)', '5 ƒ ˆ'))

    def test_utf16_with_and_without_byte_order_mark(self):
        text = 'pivo\tbeer\nčaj\ttea\nvoda\twater\n'
        for data, encoding in ((b'\xff\xfe' + text.encode('utf-16-le'), 'UTF-16 (Excel Unicode text)'),
                               (b'\xfe\xff' + text.encode('utf-16-be'), 'UTF-16 big-endian'),
                               (text.encode('utf-16-le'), 'UTF-16 (no byte order mark)')):
            self.assertEqual(M.decode_bytes(data), {'text': text, 'encoding': encoding})

    def test_utf8_byte_order_mark_is_dropped_twice_like_text_decoder(self):
        self.assertEqual(M.decode_bytes(b'\xef\xbb\xbf\xef\xbb\xbfx'), {'text': 'x', 'encoding': 'UTF-8 with BOM'})

    def test_mojibake_is_repaired(self):
        self.assertEqual(M.repair_mojibake('dÄ›kuji, Å™eka'), {'text': 'děkuji, řeka', 'repaired': True})
        self.assertEqual(M.repair_mojibake('Größe'), {'text': 'Größe', 'repaired': False})
        read = M.read_text('x.txt', 'dÄ›kuji - thank you\nÅ™eka - river\n')
        self.assertEqual(read['changes'], {'mojibake': 1})
        self.assertEqual([e['term'] for e in read['entries']], ['děkuji', 'řeka'])


class SampleImportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project, cls.reports = import_samples()

    def find(self, term, lang=None):
        found = [c for c in self.project['cards'] if c['term'] == term and (lang is None or c['lang'] == lang)]
        self.assertEqual(len(found), 1, term)
        return found[0]

    def test_formats_detected(self):
        self.assertEqual({n: (r['format'], r['label']) for n, r in self.reports.items()}, {
            'quizlet-czech-lessons.txt': ('table', 'Quizlet export'),
            'pleco-hsk1.txt': ('pleco', 'Pleco flashcard export'),
            'google-translate-saved.csv': ('phrasebook', 'Google Translate saved phrases'),
            'slovicka-excel.csv': ('table', 'Spreadsheet or list with columns'),
            'notebook-paste.txt': ('notebook', 'Typed list (word - meaning)'),
            'anki-notes-export.txt': ('anki', 'Anki notes export (plain text)'),
            'messy-vocab-tracker.csv': ('table', 'Spreadsheet or list with columns')})
        self.assertEqual(len(self.project['cards']), 240)
        self.assertEqual([s['name'] for s in self.project['sources']], SAMPLES)

    def test_pleco_categories_traditional_forms_and_pinyin(self):
        rep = self.reports['pleco-hsk1.txt']
        self.assertEqual((rep['read'], rep['changes']), (56, {'trad': 32, 'pinyin': 56}))
        c = self.find('谢谢')
        self.assertEqual((c['reading'], c['notes'], c['tags'], c['lang']), ('xièxie', 'Traditional: 謝謝', ['Greetings'], 'zh'))
        self.assertEqual(self.find('一点儿')['reading'], 'yīdiǎnr')
        self.assertEqual(self.find('北京')['reading'], 'Běijīng')

    def test_phrasebook_turns_each_pair_round(self):
        self.assertEqual(self.find('ďakujem pekne')['meaning'], 'thank you very much')
        self.assertEqual(self.find('nádraží')['lang'], 'cs')
        self.assertEqual(self.find('účet, prosím')['meaning'], 'the bill, please')

    def test_czech_excel_sheet(self):
        rep = self.reports['slovicka-excel.csv']
        self.assertEqual([(c['header'], c['role'], c['lang']) for c in rep['columns']],
                         [('Česky', 'term', 'cs'), ('Anglicky', 'meaning', 'en'), ('Lekce', 'tags', None), ('Poznámka', 'notes', None)])
        self.assertEqual(rep['changes'], {'swappedRows': 1, 'langSplit': 1, 'grammar': 1})
        self.assertEqual(rep['problems'][0]['reason'], 'No meaning given for "nádraží"')
        self.assertEqual(self.find('pátek')['meaning'], 'Friday')
        self.assertEqual(self.find('mäso')['lang'], 'sk')
        self.assertEqual((self.find('stůl')['notes'], self.find('stůl')['tags']), ('m.', ['Lekce 6']))

    def test_typed_notes(self):
        rep = self.reports['notebook-paste.txt']
        self.assertEqual(rep['changes'], {'numbering': 12, 'grammar': 1, 'swappedRows': 1})
        self.assertEqual(rep['problems'][0]['text'], 'kyselý sour')
        self.assertEqual(self.find('pálivý')['meaning'], 'spicy')
        self.assertEqual(self.find('objednat si')['notes'], 'pf.')
        self.assertIn('LEKCE 7 - v restauraci', self.find('vidlička')['tags'])
        self.assertEqual(self.find('čučoriedka')['lang'], 'sk')

    def test_anki_export(self):
        rep = self.reports['anki-notes-export.txt']
        self.assertEqual(rep['changes'], {'html': 4, 'notesSplit': 1})
        self.assertEqual(rep['problems'][0]['reason'], 'Empty back field for "začít"')
        c = self.find('učit se / naučit se')
        self.assertEqual((c['meaning'], c['notes'], c['tags']), ('to learn', 'učit = to teach', ['verbs', 'aspect', 'Slovesa']))
        self.assertEqual(self.find('vidět / uvidět')['meaning'], 'to see')

    def test_messy_tracker(self):
        rep = self.reports['messy-vocab-tracker.csv']
        self.assertEqual([c['role'] for c in rep['columns']], ['ignore', 'meaning', 'term', 'reading', 'ignore', 'notes', 'tags'])
        self.assertEqual(rep['encoding'], 'UTF-8 with BOM')
        self.assertEqual(rep['changes'], {'pinyin': 2, 'duplicates': 1})
        self.assertEqual(rep['problems'][0]['reason'], 'No word in the word column')
        self.assertEqual(rep['examples']['pinyin'], ['xia4yu3 → xiàyǔ', 'lao3 shi1 → lǎo shī'])
        self.assertEqual(self.find('老师')['reading'], 'lǎoshī')  # the Pleco card was there first and keeps its reading
        self.assertEqual(self.find('šťastný')['notes'], 'formal also: lucky')

    def test_importing_again_adds_nothing(self):
        project, _ = import_samples()
        dec = M.decode_bytes((ROOT / 'samples' / 'pleco-hsk1.txt').read_bytes())
        rep = M.import_text(project, 'pleco-hsk1.txt', dec['text'], {'today': '2026-12-12'})['report']
        self.assertEqual((rep['added'], rep['known'], len(project['cards'])), (0, 56, 240))
        self.assertEqual(len(project['sources']), len(SAMPLES))


class CollationAndGrammarTest(unittest.TestCase):
    def test_czech_order_puts_ch_after_h(self):
        words = ['chléb', 'hrad', 'cukr', 'čaj', 'ihned', 'řeka', 'rok', 'šest', 'sto', 'žena', 'zima', 'Chrudim']
        ordered = sorted(words, key=lambda w: M.collation_key(w, 'cs'))
        self.assertEqual(ordered, ['cukr', 'čaj', 'hrad', 'chléb', 'Chrudim', 'ihned', 'rok', 'řeka', 'sto', 'šest', 'zima', 'žena'])

    def test_slovak_letters(self):
        self.assertEqual(sorted(['ôsmy', 'osem', 'päť', 'pes', 'äno', 'azúr'], key=lambda w: M.collation_key(w, 'sk')),
                         ['azúr', 'äno', 'osem', 'ôsmy', 'päť', 'pes'])  # ä has its own place, straight after a
        self.assertLess(M.compare_terms('čaj', 'dům', 'cs'), 0)

    def test_sheet_rows_sort_by_language_then_alphabet(self):
        project = deck(card('a', 'chata', 'cottage'), card('b', 'hrad', 'castle'), card('c', 'kôň', 'horse', 'sk'), card('d', 'cukr', 'sugar'))
        self.assertEqual([r['term'] for r in M.sheet_rows(project)], ['cukr', 'hrad', 'chata', 'kôň'])

    def test_grammar_markers_split_off(self):
        cases = {'kniha (f.)': ('kniha', 'f.'), 'dělat [impf]': ('dělat', 'impf'), 'hrad, m.': ('hrad', 'm.'),
                 'stůl (m.) (pl.)': ('stůl', 'm.; pl.'), 'ano (yes)': ('ano (yes)', ''), 'pes, kočka': ('pes, kočka', ''),
                 'brambory (pl., f.)': ('brambory', 'pl., f.')}
        for term, (word, grammar) in cases.items():
            self.assertEqual(M.split_grammar(term), {'term': word, 'grammar': grammar}, term)


class ChecksTest(unittest.TestCase):
    def test_issues_found_and_ordered(self):
        project = deck(card('a', 'pes', 'dog'), card('b', 'pes', 'dog.'), card('c', 'mesto', 'town'), card('d', 'město', 'town'),
                       card('e', 'kôň', 'horse'), card('f', 'Thursday', 'čtvrtek'), card('g', '水', 'water', 'zh'),
                       card('h', 'byt', 'flat'), card('i', 'být', 'to be'), card('j', 'auto', 'car'), card('k', 'vůz', 'car'))
        kinds = [(i['kind'], i['severity']) for i in M.run_checks(project)]
        self.assertEqual(kinds[:4], [('language-mix', 'fix'), ('reversed', 'fix'), ('duplicate', 'fix'), ('accent-twin', 'fix')])
        self.assertIn(('no-reading', 'check'), kinds)
        self.assertIn(('minimal-pair', 'info'), kinds)
        self.assertIn(('synonyms', 'info'), kinds)

    def test_safe_fixes_merge_history_into_the_kept_card(self):
        project = deck(card('a', 'pes', 'dog', tags=['A']), card('b', 'pes', 'dog', tags=['B'], notes='m.'))
        project['states'] = {'b': {'recall': {'st': 'review', 'reps': 3, 'lapses': 0, 's': 5, 'd': 5, 'last': TODAY, 'due': TODAY, 'ivl': 5}}}
        project['log'] = [{'t': TODAY, 'c': 'b', 'd': 'r', 'g': 3, 'v': 'right', 'st': 'n'}]
        self.assertEqual(M.apply_safe_fixes(project), 1)
        self.assertEqual([c['id'] for c in project['cards']], ['a'])
        self.assertEqual((project['cards'][0]['tags'], project['cards'][0]['notes']), (['A', 'B'], 'm.'))
        self.assertEqual(project['states']['a']['recall']['reps'], 3)
        self.assertEqual(project['log'][0]['c'], 'a')

    def test_slovak_word_is_refiled_not_merged(self):
        project = deck(card('a', 'mäso', 'meat'), card('b', 'maso', 'meat'))
        M.apply_safe_fixes(project)
        self.assertEqual([(c['term'], c['lang']) for c in project['cards']], [('mäso', 'sk'), ('maso', 'cs')])

    def test_same_word_meanings_are_combined(self):
        project = deck(card('a', 'prosím', 'please'), card('b', 'prosím', "you're welcome"))
        M.apply_safe_fixes(project)
        self.assertEqual(project['cards'][0]['meaning'], "please; you're welcome")

    def test_pinyin_checks(self):
        project = deck(card('a', '你好', 'hello', 'zh', 'nihao'), card('b', '谢谢', 'thanks', 'zh', 'xie4'), card('c', '好', 'good', 'zh', 'hxo3'))
        kinds = {(i['kind'], i['cards'][0]) for i in M.run_checks(project)}
        self.assertTrue({('pinyin-tones', 'a'), ('pinyin-count', 'b'), ('pinyin-invalid', 'c')} <= kinds)


class MarkingTest(unittest.TestCase):
    def setUp(self):
        self.project = deck(card('r', 'řeka', 'river'), card('b', 'být', 'to be'), card('d', 'dělat / udělat', 'to do; to make'),
                            card('h', 'hezký', 'pretty'), card('k', 'krásný', 'pretty; beautiful'), card('s', 'krásny', 'beautiful', 'sk'),
                            card('n', 'nemocnice', 'hospital'), card('v', 'nádraží', 'railway station'),
                            card('z', '你好', 'hello', 'zh', 'nǐ hǎo'), card('u', '不是', 'is not', 'zh', 'bù shì'), card('y', '一个', 'one', 'zh', 'yī gè'))
        self.cards = {c['id']: c for c in self.project['cards']}

    def mark(self, id_, typed, dir='produce', **opts):
        return M.mark_answer(self.project, self.cards[id_], dir, typed, opts or None)

    def test_latin_verdicts_and_grades(self):
        r = self.mark('r', 'reka')
        self.assertEqual((r['verdict'], r['slips'], r['grade']), ('accent', [['dropped', 'ř', 'r']], 2))
        self.assertEqual(self.mark('b', 'bit')['slips'], [['iy', 'ý', 'i']])
        self.assertEqual(self.mark('b', 'bit')['verdict'], 'spelling')
        self.assertEqual(self.mark('n', 'nemocnise')['verdict'], 'typo')
        self.assertEqual(self.mark('d', 'dělat')['notes'], ['Also: udělat'])
        self.assertEqual((self.mark('r', '  ')['verdict'], self.mark('r', '  ')['grade']), ('blank', 1))

    def test_synonyms_and_other_languages_ask_again(self):
        r = self.mark('h', 'krásný')
        self.assertEqual((r['verdict'], r['retry'], r['grade'], r['other']['id']), ('synonym', True, None, 'k'))
        self.assertEqual(self.mark('k', 'krásny')['verdict'], 'accent')  # the accent check comes first
        self.assertEqual(self.mark('s', 'krásný')['verdict'], 'accent')

    def test_settings(self):
        self.assertEqual(self.mark('r', 'reka', slipGrade=1)['grade'], 1)
        self.assertEqual(self.mark('r', 'řeka', hinted=True)['grade'], 2)
        self.assertEqual(self.mark('z', 'ni3 hao3', zhAnswer='hanzi')['notes'], ['This deck asks for the characters.'])
        self.assertEqual(self.mark('z', 'ni4 hao3', markTones=False)['verdict'], 'right')

    def test_tones_and_tone_sandhi(self):
        self.assertEqual(self.mark('z', 'ni2 hao3')['notes'], ['Accepted ní: third-tone change before another third tone.'])
        self.assertEqual(self.mark('u', 'bu2 shi4')['notes'], ['Accepted bú: 不 becomes bú before a fourth tone.'])
        self.assertEqual(self.mark('y', 'yi2 ge4')['verdict'], 'right')
        r = self.mark('z', 'ni hao4')
        self.assertEqual((r['verdict'], r['slips']), ('tone', [['tone-missing', 3, 0, 'ni'], ['tone', 3, 4, 'hao']]))
        self.assertEqual(self.mark('z', '你好')['verdict'], 'right')
        self.assertEqual(self.mark('z', 'x')['expected'], 'nǐ hǎo  你好')

    def test_recall(self):
        self.assertEqual(self.mark('d', 'to do, to make', 'recall')['verdict'], 'right')
        self.assertEqual(self.mark('n', 'hospitl', 'recall')['verdict'], 'typo')
        # The browser model never returns "close" (markRecall reads .size on arrays); the port does the same.
        self.assertEqual(self.mark('v', 'train station', 'recall')['verdict'], 'close')


class SchedulingTest(unittest.TestCase):
    def test_review_state_for_new_cards(self):
        t = M.day_num(TODAY)
        self.assertEqual(M.review_state(None, 3, t), {'st': 'learning', 's': 3.1262, 'd': 5.314578, 'reps': 1, 'lapses': 0, 'last': t, 'due': t, 'ivl': 0})
        self.assertEqual(M.review_state(None, 4, t)['ivl'], 15)
        st = M.review_state(M.review_state(None, 3, t), 3, t)
        self.assertEqual((st['st'], st['ivl']), ('review', 4))

    def test_writing_unlocks_the_day_after_the_first_recall(self):
        project = deck(card('a', 'pes', 'dog'), card('b', 'kočka', 'cat'))
        queue = M.build_queue(project, TODAY)
        self.assertEqual([(q['id'], q['dir']) for q in queue], [('a', 'recall'), ('b', 'recall')])
        M.grade_item(project, queue[0], 3, TODAY)
        self.assertEqual([q['dir'] for q in M.build_queue(project, TODAY)], ['recall', 'recall'])  # 'a' is learning, due today
        tomorrow = M.add_days(TODAY, 1)
        self.assertIn(('a', 'produce', 'new'), [(q['id'], q['dir'], q['kind']) for q in M.build_queue(project, tomorrow)])
        self.assertNotIn(('b', 'produce'), [(q['id'], q['dir']) for q in M.build_queue(project, tomorrow)])

    def test_new_words_per_day_and_three_reviews_per_new_word(self):
        cards = [card('c%02d' % i, 'slovo%d' % i, 'word %d' % i) for i in range(20)]
        project = deck(*cards)
        project['settings'].update({'newPerDay': 3, 'directions': 'recall'})
        for c in cards[:8]:
            project['states'][c['id']] = {'recall': {'st': 'review', 's': 5, 'd': 5, 'reps': 2, 'lapses': 0, 'last': '2026-12-01', 'due': TODAY, 'ivl': 10}}
        project['states']['c00']['recall']['st'] = 'relearning'
        kinds = [q['kind'] for q in M.build_queue(project, TODAY)]
        self.assertEqual(kinds, ['relearning', 'review', 'review', 'new', 'review', 'review', 'review', 'new', 'review', 'review', 'new'])
        project['log'] = [{'t': TODAY, 'c': 'x', 'd': 'r', 'g': 3, 'v': 'right', 'st': 'n'}] * 2
        self.assertEqual([q['kind'] for q in M.build_queue(project, TODAY)].count('new'), 1)

    def test_scope_filters(self):
        project = deck(card('a', 'pes', 'dog', tags=['Lekce 1']), card('b', '狗', 'dog', 'zh', 'gǒu'), card('c', 'kočka', 'cat', suspended=True))
        project['settings']['langs'] = ['zh']
        self.assertEqual([q['id'] for q in M.build_queue(project, TODAY)], ['b'])
        project['settings'].update({'langs': [], 'tags': ['Lekce 1'], 'directions': 'produce'})
        self.assertEqual([(q['id'], q['dir']) for q in M.build_queue(project, TODAY)], [('a', 'produce')])

    def test_grade_item_writes_the_log(self):
        project = deck(card('a', 'řeka', 'river'))
        mark = M.mark_answer(project, project['cards'][0], 'produce', 'reka')
        res = M.grade_item(project, {'id': 'a', 'dir': 'produce'}, mark['grade'], TODAY, mark, ' reka ' + 'x' * 100)
        entry = project['log'][0]
        self.assertEqual({k: entry[k] for k in ('t', 'c', 'd', 'g', 'v', 'st', 'e', 'sl')},
                         {'t': TODAY, 'c': 'a', 'd': 'p', 'g': 2, 'v': 'accent', 'st': 'n', 'e': 'řeka', 'sl': [['dropped', 'ř', 'r']]})
        self.assertEqual(len(entry['a']), 80)
        self.assertEqual((res['requeue'], res['state']['due']), (True, TODAY))

    def test_leeches(self):
        project = deck(card('a', 'pes', 'dog'), card('b', 'kočka', 'cat'), card('c', 'myš', 'mouse'))
        project['states'] = {'a': {'recall': {'st': 'relearning', 's': 1, 'd': 9, 'reps': 9, 'lapses': 4, 'last': TODAY, 'due': TODAY, 'ivl': 0}}}
        project['log'] = ([{'t': TODAY, 'c': 'b', 'd': 'r', 'g': g, 'v': 'x', 'st': 'r'} for g in (1, 1, 1, 3, 3, 3)]
                          + [{'t': TODAY, 'c': 'c', 'd': 'r', 'g': 1, 'v': 'x', 'st': 'r'}] * 5)
        leeches = M.analyse(project, TODAY)['leeches']
        self.assertEqual([(x['id'], x['lapses'], x['fails'], x['reviews']) for x in leeches], [('b', 0, 3, 6), ('a', 4, 0, 0)])
        project['settings']['leechLapses'] = 5
        self.assertEqual([x['id'] for x in M.analyse(project, TODAY)['leeches']], ['b'])


class ExportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project, _ = import_samples()
        for c in cls.project['cards'][:30]:
            M.grade_item(cls.project, {'id': c['id'], 'dir': 'recall'}, 4, TODAY)

    def test_ics_lines_fold_at_75_octets_with_crlf(self):
        # Tomorrow, so the first day has new words to offer (today's allowance went on the 30 answers above).
        ics = M.to_ics(self.project, TOMORROW, {'days': 3})
        text = ics['text']
        self.assertEqual(ics['events'], 3)
        self.assertNotIn('\n', text.replace('\r\n', ''))
        lines = text.split('\r\n')[:-1]
        self.assertTrue(all(len(line.encode('utf-8')) <= 75 for line in lines))
        self.assertTrue(any(line.startswith(' ') for line in lines))
        unfolded = text.replace('\r\n ', '')
        # Semicolons stay unescaped, as in the browser model (see ics_text).
        self.assertIn('DESCRIPTION:Open your Háček deck and drill. Count worked out on 2026-12-12\\; it changes as you review.', unfolded)
        long_line = 'SUMMARY:' + 'čšřž' * 30
        folded = M.ics_fold(long_line)
        self.assertEqual(folded.replace('\r\n ', ''), long_line)
        self.assertTrue(all(len(p.encode('utf-8')) <= 75 for p in folded.split('\r\n')))

    def test_ics_times(self):
        text = M.to_ics(self.project, TOMORROW, {'time': '7:05', 'minutes': 70, 'days': 1})['text']
        self.assertIn('DTSTART:20261212T070500\r\nDTEND:20261212T081500', text)
        # Up to 10 writing cards unlocked by today's recalls, plus up to 10 new words.
        self.assertIn('SUMMARY:Háček: 0 reviews + up to 20 new', text)
        # Out-of-range times are clamped; an end past midnight wraps onto the same date, as in the browser model.
        self.assertIn('DTSTART:20261212T235900\r\nDTEND:20261213T001400', M.to_ics(self.project, TOMORROW, {'time': '25:99', 'days': 1})['text'])
        self.assertEqual(M.to_ics(self.project, TODAY, {'days': 1})['events'], 0)

    def test_csv_guards_against_formulas(self):
        project = deck(card('a', '=SUM(A1)', 'x, "y"'), card('b', '+420 123', '@home'), card('c', '-1', 'minus'))
        project['states'] = {'a': {'recall': {'st': 'review', 's': 10.0, 'd': 5, 'reps': 1, 'lapses': 2, 'last': TODAY, 'due': '2026-12-21', 'ivl': 10}}}
        csv = M.to_csv(project)
        self.assertTrue(csv.startswith('﻿id,language,word,pinyin,meaning'))
        rows = csv[1:].split('\r\n')
        self.assertEqual(rows[1], 'a,Czech,\'=SUM(A1),,"x, ""y""",,,test,2026-12-11,review,2026-12-21,10,new,,,2,')
        self.assertTrue(rows[2].startswith("b,Czech,'+420 123,,'@home,"))
        self.assertTrue(rows[3].startswith("c,Czech,'-1,"))  # a minus before a digit could start a formula
        self.assertEqual(rows[-1], '')

    def test_anki_and_quizlet(self):
        project = deck(card('a', '<b>', 'a & b', notes='n'), card('b', '你好', 'hello', 'zh', 'nǐ hǎo', tags=['HSK 1']))
        self.assertEqual(M.to_anki(project).split('\n')[5:7], ['&lt;b&gt;\ta &amp; b<br><small>n</small>\tHáček::Czech\thacek',
                                                               '你好<br>nǐ hǎo\thello\tHáček::Mandarin\thacek HSK_1'])
        self.assertEqual(M.to_quizlet(project, {'lang': 'zh'}), '你好 (nǐ hǎo)\thello\n')

    def test_project_round_trip_and_rebase(self):
        text = M.serialise_project(self.project)
        self.assertIn('"s": 15.4722', text)
        self.assertNotIn('.0,', text)
        copy = M.parse_project(text)
        self.assertEqual(copy, json.loads(text))
        M.rebase_project(copy, '2026-12-21')
        first = self.project['cards'][0]['id']
        self.assertEqual(copy['states'][first]['recall']['due'], M.add_days(self.project['states'][first]['recall']['due'], 10))
        self.assertEqual((copy['log'][0]['t'], copy['cards'][0]['added'], copy['sources'][0]['at'], copy['asAt']), ('2026-12-21',) * 4)

    def test_project_errors_and_defaults(self):
        for text, message in (('nope', 'not valid JSON'), ('{"format": "x"}', 'not a saved Háček deck'), ('{"format": "hacek-project", "version": 9}', 'newer version')):
            with self.assertRaisesRegex(ValueError, message):
                M.parse_project(text)
        p = M.parse_project('{"format": "hacek-project", "cards": [{"id": "a", "term": "b"}, {"id": "c", "term": "d"}], "states": []}')
        self.assertEqual(p['cards'][0], {'lang': 'xx', 'reading': '', 'meaning': '', 'notes': '', 'tags': [], 'source': '', 'line': 0, 'added': None, 'id': 'a', 'term': 'b'})
        self.assertIsNot(p['cards'][0]['tags'], p['cards'][1]['tags'])
        # Parity compromise: JavaScript keeps a "states" array (and then loses what is saved in it); the port starts from {}.
        self.assertEqual(p['states'], {})


if __name__ == '__main__':
    unittest.main()


class AuditFixesTest(unittest.TestCase):
    def test_headline_letter_for_a_new_learner(self):
        p = M.empty_project('2026-12-11')
        M.import_text(p, 'w.txt', 'letiště\tairport\nnádraží\tstation\npivo\tbeer\n', {'today': '2026-12-11'})
        by = {c['term']: c for c in p['cards']}
        for typed, term in (('letiste', 'letiště'), ('letiste', 'letiště'), ('letiště', 'letiště'), ('nádrazí', 'nádraží'), ('nádraží', 'nádraží'), ('nádraží', 'nádraží')):
            mark = M.mark_answer(p, by[term], 'produce', typed)
            M.grade_item(p, {'id': by[term]['id'], 'dir': 'produce'}, mark['grade'], '2026-12-11', mark, typed)
        a = M.analyse(p, '2026-12-11')
        self.assertIn(a['top']['letter'], ('ě', 'š'))
        self.assertEqual((a['top']['slips'], a['top']['opp']), (2, 3))

    def test_writing_new_words_respects_the_daily_limit(self):
        p = M.empty_project('2026-12-11')
        M.import_text(p, 'w.txt', '\n'.join(f'slovo{i}\tword {i}' for i in range(30)), {'today': '2026-12-11'})
        p['settings'].update({'directions': 'produce', 'newPerDay': 5})
        q = M.build_queue(p, '2026-12-11')
        self.assertEqual(len(q), 5)
        for item in q:
            M.grade_item(p, item, 3, '2026-12-11', None, '')
        self.assertEqual([x for x in M.build_queue(p, '2026-12-11') if x['kind'] == 'new'], [])

