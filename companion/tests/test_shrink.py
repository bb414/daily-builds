import unittest

from helpers import photo, writing
from PIL import Image

from onepdf import shrink


class Choosing(unittest.TestCase):
    def test_gentlest_that_fits(self):
        sizes = [900, 700, 500, 300, 200, 150, 100, 80]
        self.assertEqual(shrink.choose([{'sizes': sizes, 'area': 4}], 900)['pick'], [0])
        self.assertEqual(shrink.choose([{'sizes': sizes, 'area': 4}], 310)['pick'], [3])
        self.assertEqual(shrink.choose([{'sizes': sizes, 'area': 4}], 10), {'pick': [7], 'level': 7, 'fits': False, 'used': 80})

    def test_room_left_over_goes_to_the_biggest_picture(self):
        pictures = [{'sizes': [900, 700, 500, 300, 200, 150, 100, 80], 'area': a} for a in (50, 400)]
        self.assertEqual(shrink.choose(pictures, 800)['pick'], [3, 2])

    def test_a_setting_that_saves_nothing_is_never_used(self):
        self.assertEqual(shrink.cheapest([100, 120, 99, 90, 95, 40, 40, 39]), [0, 0, 0, 3, 3, 5, 5, 5])

    def test_a_picture_with_one_strength_only(self):
        fax, scan = {'sizes': [40], 'area': 400}, {'sizes': [900, 700, 500, 300, 200, 150, 100, 80], 'area': 400}
        self.assertEqual(shrink.choose([fax, scan], 250), {'pick': [0, 4], 'level': 4, 'fits': True, 'used': 240})


class Looking(unittest.TestCase):
    def test_colour(self):
        tinted = Image.merge('RGB', [writing(400, 600).point(lambda v, k=k: max(0, v - k)) for k in (0, 4, 12)])
        self.assertTrue(shrink.has_colour(photo()))
        self.assertFalse(shrink.has_colour(tinted))
        self.assertFalse(shrink.is_grey(tinted))
        self.assertTrue(shrink.is_grey(writing(400, 600).convert('RGB')))

    def test_text_and_photos_are_told_apart(self):
        self.assertTrue(shrink.looks_like_text(writing()))
        self.assertFalse(shrink.looks_like_text(photo().convert('L')))

    def test_lone_specks_are_dropped(self):
        im = Image.new('L', (200, 200), 240)
        im.putpixel((50, 50), 0)
        im.paste(0, (100, 100, 104, 104))
        made = shrink.threshold(im)
        self.assertEqual((made.getpixel((50, 50)), made.getpixel((101, 101)), made.getpixel((150, 20))), (255, 0, 255))

    def test_targets(self):
        self.assertEqual(shrink.target(2480, 3508, 300, 3), (1488, 2105))
        self.assertEqual(shrink.target(1000, 1000, 160, 3), (1000, 1000))


if __name__ == '__main__':
    unittest.main()
