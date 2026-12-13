"""Comparing the words of two versions of a page, and where a change sits."""
import unittest

import support  # noqa: F401  (puts the package on the path)
from dottedline.spots import char_x
from dottedline.textdiff import diff_words, difflib_ops, group_changes, in_spots, words_of

PLACE = [{"x": 120, "y": 150, "w": 168, "h": 40}]


def words(text):
    return [{"t": t, "x": 50 + 30 * i, "y": 100, "w": 25, "h": 10} for i, t in enumerate(text.split())]


class WordsTest(unittest.TestCase):
    def test_words_carry_their_positions(self):
        items = [{"str": "Pay  £725 now", "x": 100, "base": 200, "size": 10, "w": 65}]
        got = [(w["t"], round(w["x"], 6), round(w["w"], 6)) for w in words_of(items)]
        # Each word starts where Helvetica's letter widths put it, as the app measures it.
        it = items[0]
        want = [(t, round(char_x(it, a), 6), round(char_x(it, b) - char_x(it, a), 6)) for t, a, b in (("Pay", 0, 3), ("£725", 5, 9), ("now", 10, 13))]
        self.assertEqual(got, want)
        self.assertEqual(got[0][1], 100)
        self.assertAlmostEqual(got[2][1] + got[2][2], 165)
        self.assertEqual(words_of(items)[0]["y"], 192)


class DiffTest(unittest.TestCase):
    A = words("The Tenant will pay the Rent of £725 per calendar month")
    B = words("The Tenant will pay the Rent of £775 per month on time")

    def test_both_diffs_find_the_same_changes(self):
        for ops in (diff_words(self.A, self.B), difflib_ops(self.A, self.B)):
            changes = group_changes(ops)
            self.assertEqual([(c["type"], c["before"], c["after"]) for c in changes],
                             [("changed", "£725", "£775"), ("removed", "calendar", ""),
                              ("added", "", "on time")])
            self.assertEqual((changes[0]["lead"], changes[0]["tail"]), ("pay the Rent of", "per month"))
            self.assertEqual(changes[0]["box"], {"x": 260, "y": 100, "w": 25, "h": 10})

    def test_no_changes(self):
        self.assertEqual(group_changes(diff_words(self.A, self.A)), [])
        self.assertEqual(group_changes(difflib_ops([], [])), [])


class InSpotsTest(unittest.TestCase):
    def test_most_of_the_change_must_be_inside_the_place(self):
        self.assertTrue(in_spots({"x": 130, "y": 160, "w": 60, "h": 12}, PLACE))
        self.assertTrue(in_spots({"x": 116, "y": 140, "w": 10, "h": 10}, PLACE))
        self.assertFalse(in_spots({"x": 40, "y": 100, "w": 500, "h": 120}, PLACE))
        self.assertFalse(in_spots({"x": 270, "y": 160, "w": 60, "h": 12}, PLACE))
        self.assertFalse(in_spots({"x": 200, "y": 170, "w": 0, "h": 0}, PLACE))
        self.assertFalse(in_spots({"x": 116, "y": 140, "w": 10, "h": 10}, PLACE, slack=0))
        self.assertFalse(in_spots({"x": 130, "y": 160, "w": 60, "h": 12}, []))


if __name__ == "__main__":
    unittest.main()
