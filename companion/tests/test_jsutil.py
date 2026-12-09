"""JavaScript behaviour the port depends on: rounding, formatting, key order."""

import unittest

from in_their_words import jsutil as J


class Rounding(unittest.TestCase):
    def test_math_round_is_half_up_not_bankers(self):
        self.assertEqual(J.math_round(0.5), 1)
        self.assertEqual(J.math_round(2.5), 3)
        self.assertEqual(J.math_round(-2.5), -2)
        self.assertEqual(J.math_round(0.49999999999999994), 0)
        self.assertEqual(round(2.5), 2)  # what Python would have done

    def test_js_round_to_places(self):
        self.assertEqual(J.js_round(0.12345, 4), 0.1235)
        self.assertEqual(J.js_round(1.005, 2), 1.0)  # 1.005 * 100 is 100.49999999999999 in binary
        self.assertEqual(J.js_round(2 / 3, 4), 0.6667)

    def test_to_fixed_uses_the_exact_binary_value(self):
        self.assertEqual(J.to_fixed(0.125, 2), '0.13')  # exactly representable: rounds up
        self.assertEqual(J.to_fixed(0.535, 2), '0.54')
        self.assertEqual(J.to_fixed(1.005, 2), '1.00')
        self.assertEqual(J.to_fixed(-0.0277, 2), '-0.03')
        self.assertEqual(J.to_fixed(-0.0, 2), '0.00')
        self.assertEqual(J.to_fixed(94.24000000000001, 1), '94.2')


class NumberText(unittest.TestCase):
    def test_num_str_matches_number_to_string(self):
        cases = {3.0: '3', 0.1 + 0.2: '0.30000000000000004', 1e21: '1e+21', 1.5e-7: '1.5e-7', 0.000001: '0.000001',
                 123456789012345680000.0: '123456789012345680000', -2.5: '-2.5', 7: '7'}
        for v, want in cases.items():
            self.assertEqual(J.num_str(v), want, v)

    def test_locale_int_uses_commas(self):
        self.assertEqual(J.locale_int(309), '309')
        self.assertEqual(J.locale_int(1234567), '1,234,567')


class Strings(unittest.TestCase):
    def test_trim_uses_javascript_whitespace(self):
        self.assertEqual(J.trim('\ufeff\u00a0 hi \u2003\n'), 'hi')
        self.assertEqual(J.trim('\x1c hi'), '\x1c hi')  # Python's strip() would remove it

    def test_lengths_and_slices_count_utf16_units(self):
        s = 'ab\U0001f44dcd'
        self.assertEqual(J.jlen(s), 6)
        self.assertEqual(J.js_slice(s, 0, 3), 'ab\ud83d')
        self.assertEqual(J.js_slice(s, -2), 'cd')
        self.assertEqual(J.js_slice('plain', -3), 'ain')

    def test_string_order_is_by_utf16_code_units(self):
        astral, high = '\U0001f600', '\uff01'
        self.assertTrue(J.str_lt(astral, high))  # surrogates sort below U+FF01 in JavaScript
        self.assertFalse(astral < high)

    def test_object_keys_put_integer_keys_first(self):
        d = {'researcher': 1, '7': 2, 'b': 3, '10': 4, '01': 5}
        self.assertEqual(J.js_keys(d), ['7', '10', 'researcher', 'b', '01'])


class Regexes(unittest.TestCase):
    def test_dollar_means_end_of_input(self):
        self.assertIsNone(J.jsre('a$').search('a\n'))
        self.assertIsNotNone(J.jsre('a$').search('xa'))

    def test_whitespace_and_dot_follow_javascript(self):
        self.assertIsNotNone(J.jsre(r'^\s$').search('\ufeff'))
        self.assertIsNone(J.jsre(r'^\s$').search('\x1c'))
        self.assertEqual(J.jsre('a(.*)').search('a12\u2028x').group(1), '12')
        self.assertIsNotNone(J.jsre(r'[\s,]').search('\u3000'))

    def test_word_boundaries_and_digits_are_ascii(self):
        self.assertIsNone(J.jsre(r'\d').search('\u0663'))
        self.assertIsNotNone(J.jsre(r'\bcaf').search('\u00e9caf'))

    def test_comparator_chain_treats_nan_as_falsy(self):
        self.assertEqual(J.chain(None, 0, -3), -3)
        self.assertEqual(J.chain(0, 0), 0)
        self.assertEqual(J.sign(None), 0)
        self.assertIsNone(J.sub(None, 2))

    def test_fsum_adds_left_to_right(self):
        vals = [0.1] * 10
        self.assertEqual(J.fsum(vals), 0.9999999999999999)
        self.assertEqual(J.plain({'a': 2.0, 'b': [float('nan'), 1.5]}), {'a': 2, 'b': [None, 1.5]})


if __name__ == '__main__':
    unittest.main()
