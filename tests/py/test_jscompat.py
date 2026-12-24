"""The JavaScript behaviours the port depends on."""

import unittest

from pencilled import jscompat as js


class RegexTranslationTest(unittest.TestCase):
    def test_dollar_means_the_very_end(self):
        self.assertTrue(js.test('a$', 'a'))
        self.assertFalse(js.test('a$', 'a\n'))  # Python's own $ would match here
        self.assertTrue(js.test('a$', 'a\nb', 'm'))

    def test_white_space_is_the_javascript_set(self):
        self.assertTrue(js.test('^\\s$', '\ufeff'))
        self.assertFalse(js.test('^\\s$', '\x1c'))
        self.assertFalse(js.test('^\\s$', '\x85'))
        self.assertTrue(js.test('^[^\\s]$', '\x85'))

    def test_word_boundaries_and_digits_are_ascii(self):
        self.assertTrue(js.test('f\\b', 'caf\u00e9'))
        self.assertFalse(js.test('\\d', '\u0663'))

    def test_dot_stops_at_every_line_end(self):
        self.assertFalse(js.test('^a.b$', 'a\u2028b'))
        self.assertTrue(js.test('^a[\\s\\S]b$', 'a\nb'))
        self.assertTrue(js.test('^a[^]b$', 'a\rb'))

    def test_case_folding_only_for_ascii(self):
        self.assertTrue(js.test('^abc$', 'ABC', 'i'))
        self.assertFalse(js.test('^[a-z]$', '\u212a', 'i'))  # the Kelvin sign is not a K in JS

    def test_replace_first_or_all_with_templates(self):
        self.assertEqual(js.replace('(\\d)(st|nd)', '1st 2nd', '$1', 'g'), '1 2')
        self.assertEqual(js.replace('o', 'foo', '0'), 'f0o')
        self.assertEqual(js.replace('x', 'axb', '[$&$$]'), 'a[x$]b')


class NumberTest(unittest.TestCase):
    def test_math_round_rounds_halves_up(self):
        self.assertEqual([js.js_round(x) for x in (0.5, 1.5, 2.5, -0.5, -1.5, 0.49999999999999994)], [1, 2, 3, 0, -1, 0])

    def test_number_to_text(self):
        cases = {1e21: '1e+21', 1e-7: '1e-7', 123e-20: '1.23e-18', 0.000001: '0.000001', 1.5e300: '1.5e+300', -0.0: '0',
                 420 / 1440: '0.2916666666666667', 2 ** 53: '9007199254740992', 7.0: '7', float('nan'): 'NaN'}
        for v, want in cases.items():
            self.assertEqual(js.num_str(v), want, v)

    def test_to_fixed_uses_the_exact_value(self):
        self.assertEqual([js.to_fixed(x, 2) for x in (1.005, 2.675, 0.125, -0.001, 8)], ['1.00', '2.67', '0.13', '-0.00', '8.00'])
        self.assertEqual(js.to_fixed(2.5, 0), '3')

    def test_unary_plus(self):
        self.assertEqual(js.js_number(' 12 '), 12)
        self.assertEqual(js.js_number(''), 0)
        self.assertEqual(js.js_number('0x1A'), 26)
        self.assertEqual(js.js_number('1e3'), 1000)
        self.assertTrue(js.is_nan(js.js_number('1_0')))
        self.assertTrue(js.is_nan(js.js_number('inf')))
        self.assertEqual(js.js_number('Infinity'), js.INF)

    def test_division_and_remainder(self):
        self.assertEqual(js.jmod(-7, 3), -1)
        self.assertEqual(js.jdiv(9, 3), 3)
        self.assertIsInstance(js.jdiv(9, 3), int)
        self.assertEqual(js.jfloor(-0.5), -1)


class ObjectAndStringTest(unittest.TestCase):
    def test_object_keys_put_array_indices_first(self):
        d = {'b': 1, '10': 2, 'a': 3, '2': 4, '-1': 5, '01': 6}
        self.assertEqual(js.js_keys(d), ['2', '10', 'b', 'a', '-1', '01'])
        self.assertEqual(js.js_keys({5: 1, -3: 2, 1: 3}), [1, 5, -3])

    def test_lengths_and_slices_in_utf16_units(self):
        s = 'a\U0001F370b'
        self.assertEqual(js.jslen(s), 4)
        self.assertEqual(js.jsslice(s, 0, 3), 'a\U0001F370')
        self.assertEqual(js.code_units('\U0001F370'), [0xd83c, 0xdf70])

    def test_string_order_is_by_code_unit(self):
        self.assertTrue(js.str_lt('\U00010000', '\uffff'))

    def test_json_like_json_stringify(self):
        self.assertEqual(js.json_stringify({'a': [1, 2.5, None, js.UNDEF], 'b': js.UNDEF, '1': True}), '{"1":true,"a":[1,2.5,null,null]}')
        self.assertEqual(js.json_stringify({'x': {'y': []}}, 1), '{\n "x": {\n  "y": []\n }\n}')
        self.assertEqual(js.json_stringify('\u2028\x01\ud800'), '"\u2028\\u0001\\ud800"')

    def test_truthiness(self):
        self.assertFalse(js.truthy(float('nan')))
        self.assertTrue(js.truthy([]))
        self.assertTrue(js.truthy({}))
        self.assertFalse(js.truthy(''))


if __name__ == '__main__':
    unittest.main()
