"""The JavaScript-compatible helpers in dottedline.common."""
import math
import unittest

import support  # noqa: F401  (puts the package on the path)
from dottedline.common import (clamp, collate_key, js_len, js_number, js_round, js_slice, js_string, js_trim,
                               number_text, plain, unique)


class JsRoundTest(unittest.TestCase):
    def test_halves_round_up_like_math_round(self):
        self.assertEqual(js_round(2.5), 3)
        self.assertEqual(js_round(-2.5), -2)
        self.assertEqual(js_round(0.125, 2), 0.13)
        self.assertEqual(round(0.125, 2), 0.12)   # Python's own rounding differs

    def test_decimal_places_and_non_finite(self):
        self.assertEqual(js_round(780.894, 2), 780.89)
        self.assertEqual(js_round(48.04, 1), 48.0)
        self.assertTrue(math.isinf(js_round(math.inf, 2)))


class StringTest(unittest.TestCase):
    def test_trim_uses_javascript_white_space(self):
        self.assertEqual(js_trim("\u00a0 name \ufeff"), "name")
        self.assertEqual(js_trim("\x1cname"), "\x1cname")   # Python's strip() would remove it

    def test_lengths_and_slices_count_utf16_units(self):
        self.assertEqual(js_len("a\U0001F600b"), 4)
        self.assertEqual(js_slice("ab\U0001F600cd", 3), "ab")
        self.assertEqual(js_slice("abcdef", 4), "abcd")

    def test_string_and_number_conversions(self):
        self.assertEqual(js_string(12.0), "12")
        self.assertEqual(js_string(True), "true")
        self.assertEqual(js_string([1, None, "x"]), "1,,x")
        self.assertEqual(js_string({}), "[object Object]")
        self.assertEqual(js_number(" 12 "), 12)
        self.assertEqual(js_number(None), 0)
        self.assertTrue(math.isnan(js_number("abc")))
        self.assertEqual(number_text(0.5), "0.5")
        self.assertEqual(number_text(math.nan), "NaN")

    def test_plain_turns_whole_floats_into_ints(self):
        self.assertEqual(plain({"a": [1.0, 2.5, {"b": 3.0}]}), {"a": [1, 2.5, {"b": 3}]})
        self.assertIsInstance(plain(780.0), int)


class OrderingTest(unittest.TestCase):
    def test_collation_ignores_case_and_accents_first(self):
        names = ["Tenant", "Élève", "agent", "Landlord"]
        self.assertEqual(sorted(names, key=collate_key), ["agent", "Élève", "Landlord", "Tenant"])

    def test_small_helpers(self):
        self.assertEqual(clamp(5, 0, 3), 3)
        self.assertEqual(clamp(-1, 0, 3), 0)
        self.assertEqual(unique([3, 1, 3, 2, 1]), [3, 1, 2])


if __name__ == "__main__":
    unittest.main()
