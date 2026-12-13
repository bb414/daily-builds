"""Lifting ink off photos: the algorithm, its warnings and the sample photo."""
import os
import unittest

from PIL import Image, ImageDraw

import support
from dottedline.common import UserError
from dottedline.ink import art_from_photo, ink_warnings, lift_ink, load_photo


def synthetic(w=120, h=60):
    """A pale page with a shadow growing to the right, a dark stroke and a few specks."""
    img = Image.new("RGBA", (w, h))
    px = img.load()
    for y in range(h):
        for x in range(w):
            v = 235 - int(70 * x / w)
            px[x, y] = (v, v, v - 4, 255)
    d = ImageDraw.Draw(img)
    d.line([(15, 40), (40, 15), (70, 42), (100, 18)], fill=(30, 35, 90, 255), width=4)
    for x, y in ((8, 8), (110, 52)):
        px[x, y] = (20, 20, 20, 255)
    return img


class LiftTest(unittest.TestCase):
    def test_the_stroke_is_kept_and_the_shadow_and_specks_are_not(self):
        img = synthetic()
        res = lift_ink(img.tobytes(), img.width, img.height)
        self.assertTrue(res["found"])
        self.assertEqual(res["blobs"], 1)
        self.assertEqual(res["specks"], 2)
        x0, y0, cw, ch = res["crop"]
        self.assertLess(x0, 16)
        self.assertGreater(x0 + cw, 99)
        self.assertEqual(len(res["alpha"]), cw * ch)
        mask = Image.frombytes("L", (cw, ch), res["alpha"])
        self.assertEqual(mask.getpixel((40 - x0, 15 - y0 + 1)), 255)
        self.assertEqual(mask.getpixel((cw - 1, ch - 1)), 0)
        self.assertLess(res["coverage"], 0.35)

    def test_strength_changes_what_counts_as_ink(self):
        img = synthetic()
        weak = lift_ink(img.tobytes(), img.width, img.height, strength=0.0)
        strong = lift_ink(img.tobytes(), img.width, img.height, strength=1.0)
        self.assertGreaterEqual(sum(1 for v in weak["alpha"] if v > 127), sum(1 for v in strong["alpha"] if v > 127))

    def test_a_blank_page_has_no_ink(self):
        img = Image.new("RGBA", (40, 30), (240, 240, 240, 255))
        res = lift_ink(img.tobytes(), 40, 30)
        self.assertFalse(res["found"])
        self.assertEqual(ink_warnings(res, 40, 30)[0][:20], "No ink was found. Tr")

    def test_warnings(self):
        small = {"found": True, "coverage": 0.5, "blobs": 70, "w": 100, "h": 20, "crop": [0, 0, 100, 20]}
        warnings = ink_warnings(small, 100, 20)
        self.assertEqual(len(warnings), 4)
        self.assertIn("(100 by 20 pixels)", warnings[2])
        self.assertEqual(ink_warnings({"found": True, "coverage": 0.1, "blobs": 3, "w": 600, "h": 200,
                                       "crop": [10, 10, 600, 200]}, 1400, 875), [])


class PhotoTest(unittest.TestCase):
    def test_the_sample_photo_is_turned_upright_and_lifted(self):
        img, orientation = load_photo(support.sample("signature-photo.jpg"))
        self.assertEqual(orientation, 6)
        self.assertGreater(img.width, img.height)
        self.assertEqual(max(img.size), 1400)
        art, warnings, notes = art_from_photo(support.sample("signature-photo.jpg"), 0.5, "#1f2f9e")
        self.assertEqual(warnings, [])
        self.assertIn("orientation 6", notes[0])
        self.assertEqual(art["type"], "image")
        self.assertEqual(art["source"], "photo")
        self.assertGreater(art["w"], 2 * art["h"])
        self.assertTrue(art["png"].startswith("data:image/png;base64,"))

    def test_unreadable_photos(self):
        with self.assertRaisesRegex(UserError, "does not exist"):
            load_photo("/no/such/photo.jpg")
        with support.TempDir() as d:
            path = os.path.join(d, "not-a-photo.jpg")
            with open(path, "w") as f:
                f.write("hello")
            with self.assertRaisesRegex(UserError, "not a photo"):
                load_photo(path)


if __name__ == "__main__":
    unittest.main()
