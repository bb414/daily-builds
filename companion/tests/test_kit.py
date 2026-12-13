"""The signing kit: checking it, loading it, and its pictures."""
import io
import json
import os
import unittest

from PIL import Image

import support
from dottedline.common import UserError
from dottedline.kit import (data_url_from_png, hex_to_rgb, initials_of, load_kit, png_from_data_url, tinted_picture,
                            validate_kit)


def png_url(w=30, h=10, colour=(0, 0, 0, 255)):
    buf = io.BytesIO()
    Image.new("RGBA", (w, h), colour).save(buf, "PNG")
    return data_url_from_png(buf.getvalue())


def write_kit(folder, kit):
    path = os.path.join(folder, "kit.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(kit, f)
    return path


class ValidateTest(unittest.TestCase):
    def test_the_sample_kit(self):
        with open(support.sample("sample-kit.json"), encoding="utf-8") as f:
            res = validate_kit(json.load(f))
        kit = res["kit"]
        self.assertEqual(res["problems"], [])
        self.assertEqual((kit["name"], kit["initials"], kit["position"], kit["ink"]),
                         ("Alex Morgan", "AM", "Treasurer", "#1f2f9e"))
        self.assertEqual(kit["signature"]["type"], "drawn")
        self.assertEqual(kit["signature"]["width"], 5)
        self.assertEqual(len(kit["signature"]["strokes"][0][0]), 3)

    def test_bad_kits_are_explained(self):
        self.assertEqual(validate_kit(None), {"kit": None, "problems": ["This is not a signing kit file."]})
        self.assertEqual(validate_kit("text")["kit"], None)
        res = validate_kit({"name": "Jo Bloggs-Smith", "dateFormat": "nonsense", "ink": "blue",
                            "signature": {"type": "drawn", "strokes": [[["a", "b"]], "x"]},
                            "initialsMark": {"type": "carved"}})
        self.assertEqual(res["problems"], [
            "The file does not say it is a Dotted line signing kit; reading it anyway.",
            "The signature has no usable points.",
            "The initials is of an unknown type (carved).",
            "There is no signature in this kit yet."])
        kit = res["kit"]
        self.assertEqual((kit["dateFormat"], kit["ink"], kit["initials"]), ("dd/mm/yyyy", "#1f2f9e", "JBS"))

    def test_each_kind_of_artwork(self):
        res = validate_kit({"format": "dotted-line-kit", "name": "A" * 200,
                            "signature": {"type": "typed", "text": "Alex Morgan"},
                            "initialsMark": {"type": "image", "png": "data:image/gif;base64,AAAA"}})
        self.assertEqual(len(res["kit"]["name"]), 120)
        self.assertEqual(res["kit"]["signature"], {"type": "typed", "text": "Alex Morgan", "font": "flowing"})
        self.assertIn("The initials should be a PNG picture.", res["problems"])
        drawn = validate_kit({"signature": {"type": "drawn", "strokes": [[[1, 2, 3, 0.5, 9]]], "width": 50}})
        self.assertEqual(drawn["kit"]["signature"], {"type": "drawn", "strokes": [[[1, 2, 3, 0.5]]], "width": 20})
        img = validate_kit({"signature": {"type": "image", "png": png_url(), "w": "40"}})["kit"]["signature"]
        self.assertEqual((img["w"], img["h"], img["source"]), (40, 0, "photo"))

    def test_initials(self):
        self.assertEqual(initials_of("alex  morgan-smith jones extra"), "AMSJ")
        self.assertEqual(initials_of(""), "")
        self.assertEqual(hex_to_rgb("#1f2f9e"), (31, 47, 158))


class LoadTest(unittest.TestCase):
    def test_loading_problems_are_plain(self):
        with support.TempDir() as d:
            with self.assertRaisesRegex(UserError, "does not exist"):
                load_kit(os.path.join(d, "missing.json"))
            bad = os.path.join(d, "bad.json")
            with open(bad, "w") as f:
                f.write("{not json")
            with self.assertRaisesRegex(UserError, "could not be read as JSON"):
                load_kit(bad)
            with self.assertRaisesRegex(UserError, "no signature yet"):
                load_kit(write_kit(d, {"format": "dotted-line-kit", "name": "Jo"}))
            with self.assertRaisesRegex(UserError, "typed"):
                load_kit(write_kit(d, {"signature": {"type": "typed", "text": "Jo"}}))

    def test_a_typed_signature_with_a_picture_is_kept(self):
        with support.TempDir() as d:
            url = png_url()
            kit, problems = load_kit(write_kit(d, {"format": "dotted-line-kit", "name": "Jo",
                                                   "signature": {"type": "typed", "text": "Jo", "png": url}}))
            self.assertEqual(kit["signature"]["png"], url)
            self.assertEqual(problems, [])

    def test_pictures_are_tinted_with_the_ink(self):
        img = tinted_picture(png_url(4, 2, (200, 10, 10, 128)), "#1f2f9e")
        self.assertEqual(img.getpixel((0, 0)), (31, 47, 158, 128))
        self.assertEqual(png_from_data_url(png_url())[:4], b"\x89PNG")
        with self.assertRaises(UserError):
            tinted_picture("data:image/png;base64,AAAA", "#000000")


if __name__ == "__main__":
    unittest.main()
