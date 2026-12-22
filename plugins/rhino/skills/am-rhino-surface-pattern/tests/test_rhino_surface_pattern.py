"""Offline tests for the surface pattern script (no Rhino needed). Run: python -m unittest discover -s tests"""
import importlib.util
import math
import os
import unittest
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location(
    "rhino_surface_pattern", os.path.join(HERE, "..", "scripts", "rhino_surface_pattern.py"))
sp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sp)

GOOD = {"mode": "preview", "pattern": "circles", "size": 1.0, "spacing": 2.0}


class Inputs(unittest.TestCase):
    def test_default_mode_is_read_only_and_needs_nothing(self):
        self.assertEqual(sp.validate_inputs({}), [])

    def test_good_preview(self):
        self.assertEqual(sp.validate_inputs(GOOD), [])

    def test_each_bad_value_is_refused(self):
        for bad in ({"mode": "delete"}, {"pattern": "stars"}, {"size": 0}, {"size": "1"}, {"size": True},
                    {"spacing": 0.5}, {"spacing": None}, {"angle": float("nan")}, {"offset": "up"},
                    {"aspect": 0}, {"method": "magic"}, {"pattern": "curves"}):
            self.assertEqual(len(sp.validate_inputs(dict(GOOD, **bad))), 1, bad)

    def test_apply_needs_the_count_of_the_approved_preview(self):
        self.assertEqual(len(sp.validate_inputs(dict(GOOD, mode="apply"))), 1)
        self.assertEqual(len(sp.validate_inputs(dict(GOOD, mode="apply", expect_count=True))), 1)
        self.assertEqual(sp.validate_inputs(dict(GOOD, mode="apply", expect_count=12)), [])


class Shapes(unittest.TestCase):
    def test_open_sheet_and_sheet_with_window(self):
        self.assertEqual(sp.shape_problems(False, True, 1, [100.0], 1), [])
        self.assertEqual(sp.shape_problems(False, True, 1, [6.0, 100.0], 0), [])

    def test_refused_shapes(self):
        cases = {"closed": (True, True, 1, [], 2), "pipe": (False, True, 1, [31.4, 31.4], 0),
                 "pieces": (False, True, 2, [10.0, 100.0], 2), "ring": (False, True, 1, [10.0], -1),
                 "meet at one edge": (False, False, 1, [100.0], 1)}
        for word, args in cases.items():
            got = sp.shape_problems(*args)
            self.assertEqual(len(got), 1, word)
            self.assertIn(word, got[0])


class Pattern(unittest.TestCase):
    def test_row_and_neighbor_distance(self):
        pts = sp.lattice("circles", 2.0, 1.0, (0, 0, 20, 20), 0)
        nearest = min(math.dist(pts[0], p) for p in pts[1:])
        self.assertAlmostEqual(nearest, 2.0)

    def test_lattice_covers_the_box_at_any_angle(self):
        for angle in (0, 17, 45, 90):
            n = len(sp.lattice("hexagons", 1.0, 1.0, (0, 0, 40, 10), angle))
            self.assertAlmostEqual(n / sp.lattice_estimate("hexagons", 1.0, 1.0, 400.0), 1.0, delta=0.06)

    def test_cells_do_not_overlap_when_spacing_equals_size(self):
        # Neighbor cells touch: the area of all cells is the area of the grid.
        for pattern, aspect in (("hexagons", 1.0), ("diamonds", 2.0)):
            pts = sp.cell_outline(pattern, (0, 0), 3.0, aspect, 25, 0.2)
            area = sp.outline_area_3d([(x, y, 0.0) for x, y in pts])
            self.assertAlmostEqual(area * sp.lattice_estimate(pattern, 3.0, aspect, 1.0), 1.0)

    def test_cell_is_closed_and_has_the_size(self):
        pts = sp.cell_outline("circles", (5, 5), 2.0, 1.0, 0, 0.05)
        self.assertEqual(pts[0], pts[-1])
        self.assertTrue(all(abs(math.dist(p, (5, 5)) - 1.0) < 1e-9 for p in pts))
        w = [p[0] for p in sp.cell_outline("hexagons", (0, 0), 2.0, 1.0, 0, 0.1)]
        self.assertAlmostEqual(max(w) - min(w), 2.0)

    def test_point_in_polygon(self):
        square = [(0, 0), (2, 0), (2, 2), (0, 2)]
        self.assertTrue(sp.point_in_polygon((1, 1), square))
        self.assertFalse(sp.point_in_polygon((3, 1), square))


class Distortion(unittest.TestCase):
    TRI = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]

    def test_same_triangle_has_no_error(self):
        a, b, area = sp.triangle_stretch([(0, 0, 0), (0, 3, 4), (1, 0, 0)], [(0, 0), (5, 0), (0, 1)])
        self.assertAlmostEqual(a, 1.0)
        self.assertAlmostEqual(b, 1.0)
        self.assertAlmostEqual(area, 2.5)

    def test_stretch_in_one_direction(self):
        a, b, _ = sp.triangle_stretch(self.TRI, [(0, 0), (1.5, 0), (0, 0.8)])
        self.assertAlmostEqual(a, 1.5)
        self.assertAlmostEqual(b, 0.8)
        self.assertAlmostEqual(sp.length_error(a, b), 0.5)
        self.assertAlmostEqual(sp.length_error(1.0, 0.5), 1.0)

    def test_flipped_triangle_has_negative_area(self):
        self.assertLess(sp.triangle_stretch(self.TRI, [(0, 0), (0, 1), (1, 0)])[2], 0)

    def test_triangle_with_no_area(self):
        self.assertIsNone(sp.triangle_stretch([(0, 0, 0), (1, 0, 0), (2, 0, 0)], [(0, 0), (1, 0), (2, 0)]))

    def test_percentile_uses_the_weight(self):
        self.assertEqual(sp.weighted_percentile([(0.9, 1), (0.1, 99)], 0.95), 0.1)
        self.assertEqual(sp.weighted_percentile([(0.9, 10), (0.1, 90)], 0.95), 0.9)

    def test_a_folded_result_is_never_picked(self):
        r = {"size": {"usable": False, "length_error_p95": 0.01, "size_error_p95": 0.0},
             "angle": {"usable": True, "length_error_p95": 0.3, "size_error_p95": 0.1},
             "balanced": {"usable": True, "length_error_p95": 0.2, "size_error_p95": 0.1}}
        self.assertEqual(sp.pick_method(r), "balanced")
        self.assertIsNone(sp.pick_method({"size": {"usable": False, "why": "x"}}))

    def test_nearly_equal_methods_give_the_most_even_size(self):
        r = {"size": {"usable": True, "length_error_p95": 0.37, "size_error_p95": 0.06},
             "angle": {"usable": True, "length_error_p95": 0.355, "size_error_p95": 0.3}}
        self.assertEqual(sp.pick_method(r), "size")
        r["angle"]["length_error_p95"] = 0.337  # the same shape in millimetres: no sudden change
        self.assertEqual(sp.pick_method(r), "size")
        r["size"]["length_error_p95"] = 0.7
        self.assertEqual(sp.pick_method(r), "angle")

    def test_size_error(self):
        self.assertAlmostEqual(sp.size_error(2.0, 0.5), 0.0)
        self.assertAlmostEqual(sp.size_error(0.5, 0.5), 1.0)

    def test_rating(self):
        self.assertEqual([sp.rating(e) for e in (0.01, 0.1, 0.4)], ["low", "medium", "high"])


class EdgeAndPicture(unittest.TestCase):
    def test_edge_point_stops_at_the_border(self):
        inside = lambda x, y: True if x <= 1.0 else None
        x, _ = sp.edge_point(inside, (0.5, 0.0), (3.0, 0.0))
        self.assertAlmostEqual(x, 1.0, places=5)
        self.assertLessEqual(x, 1.0)

    def test_picture_is_valid_svg_with_every_line(self):
        sq = [(0, 0), (1, 0), (1, 1), (0, 0)]
        sq3 = [(x, y, 0.0) for x, y in sq]
        root = ET.fromstring(sp.svg_picture([sq], [sq, sq], [sq3], [sq3, sq3]))
        self.assertEqual(len([e for e in root if e.tag.endswith("polyline")]), 6)


if __name__ == "__main__":
    unittest.main()
