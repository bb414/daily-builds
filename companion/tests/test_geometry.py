"""Page geometry: /Rotate, offset boxes and the two coordinate spaces."""
import unittest

import support  # noqa: F401
from dottedline.geometry import (display_to_user, image_placement, norm_rotate, page_geom, page_view,
                                 user_rect_to_display, user_to_display)

VIEW = [20, 30, 575, 812]


class GeometryTest(unittest.TestCase):
    def test_rotation_swaps_width_and_height(self):
        self.assertEqual(page_geom(VIEW, 0)["W"], 555)
        g = page_geom(VIEW, 90)
        self.assertEqual((g["W"], g["H"]), (782, 555))
        self.assertEqual(page_geom([575, 812, 20, 30], -90)["rotate"], 270)

    def test_round_trip_for_every_rotation(self):
        for r in (0, 90, 180, 270):
            g = page_geom(VIEW, r)
            for dx, dy in ((0, 0), (10, 20), (g["W"], g["H"]), (123.5, 7.25)):
                ux, uy = display_to_user(dx, dy, g)
                back = user_to_display(ux, uy, g)
                self.assertAlmostEqual(back[0], dx)
                self.assertAlmostEqual(back[1], dy)

    def test_top_left_of_the_display_is_the_right_user_corner(self):
        self.assertEqual(display_to_user(0, 0, page_geom(VIEW, 0)), [20, 812])
        self.assertEqual(display_to_user(0, 0, page_geom(VIEW, 90)), [20, 30])
        self.assertEqual(display_to_user(0, 0, page_geom(VIEW, 180)), [575, 30])
        self.assertEqual(display_to_user(0, 0, page_geom(VIEW, 270)), [575, 812])

    def test_rectangles_and_image_placement(self):
        g = page_geom(VIEW, 90)
        box = user_rect_to_display([100, 200, 160, 220], g)
        self.assertEqual(box, {"x": 170, "y": 80, "w": 20, "h": 60})
        p = image_placement({"x": 50, "y": 60, "w": 40, "h": 10}, g)
        self.assertEqual((p["x"], p["y"], p["rotate"]), (90, 80, 90))

    def test_normalising_rotation(self):
        self.assertEqual([norm_rotate(r) for r in (None, 0, 89, 450, -90, -270)], [0, 0, 90, 90, 270, 90])

    def test_visible_box_is_the_cropbox_inside_the_mediabox(self):
        self.assertEqual(page_view([0, 0, 595, 842], [20, 30, 575, 812]), [20, 30, 575, 812])
        self.assertEqual(page_view([0, 0, 595, 842], [500, 800, 700, 900]), [500, 800, 595, 842])
        self.assertEqual(page_view([0, 0, 595, 842], [700, 900, 800, 1000]), [0, 0, 595, 842])
        self.assertEqual(page_view(None, None), [0, 0, 612, 792])


if __name__ == "__main__":
    unittest.main()
