"""Offline tests for the relief and hole functions (no Rhino needed). Run: python -m unittest discover -s tests"""
import importlib.util
import math
import os
import struct
import unittest
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location(
    "rhino_surface_pattern", os.path.join(HERE, "..", "scripts", "rhino_surface_pattern.py"))
sp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sp)

CURVES = {"mode": "preview", "pattern": "circles", "size": 1.0, "spacing": 2.0}
RELIEF = {"mode": "preview", "result": "relief", "pattern": "ribs", "spacing": 1.0, "height": 0.2}
HOLES = dict(CURVES, result="holes", thickness=0.1)


def sheet(n=6, side=6.0):
    """A flat square sheet: points (x, y, z, u, v) and triangles."""
    pts = [(side * i / n, side * j / n, 0.0, side * i / n, side * j / n) for j in range(n + 1) for i in range(n + 1)]
    tris = []
    for j in range(n):
        for i in range(n):
            a = j * (n + 1) + i
            tris += [(a, a + 1, a + n + 2), (a, a + n + 2, a + n + 1)]
    return pts, tris


def sheet_area(pts, tris):
    return sum(sp.cross_of(pts[a], pts[b], pts[c])[2] / 2.0 for a, b, c in tris)


def edge_use(tris):
    use = {}
    for a, b, c in tris:
        for e in ((a, b), (b, c), (c, a)):
            use[e] = use.get(e, 0) + 1
    return use


class Inputs(unittest.TestCase):
    def test_good_inputs(self):
        for good in (RELIEF, HOLES, dict(HOLES, size=100, spacing=110), dict(HOLES, size_min=0.4, fade="left"), dict(RELIEF, height=-0.2)):
            self.assertEqual(sp.validate_inputs(good), [], good)

    def test_each_bad_value_is_refused(self):
        for base, bad in ((RELIEF, {"height": 0}), (RELIEF, {"spacing": 0}), (RELIEF, {"pattern": "circles"}),
                          (RELIEF, {"fade": "north"}), (RELIEF, {"seed": 1.5}), (RELIEF, {"border_fade": -1}),
                          (RELIEF, {"center": [0.5]}), (RELIEF, {"result": "solid"}), (HOLES, {"thickness": 0}),
                          (HOLES, {"pattern": "maze"}), (HOLES, {"size_min": 0.4}), (HOLES, {"spacing": 1.05}),
                          (HOLES, {"size_min": 2.0, "fade": "left"}), (HOLES, {"fade": "left"}),
                          (RELIEF, {"center": [50, 50]}), (CURVES, {"pattern": "maze"})):
            self.assertEqual(len(sp.validate_inputs(dict(base, **bad))), 1, bad)


class Relief(unittest.TestCase):
    def test_height_is_from_0_to_1_and_has_no_step(self):
        for name in sp.RELIEF_PATTERNS:
            f = sp.relief_function(name, 1.0, 20, 1.0, 3, (0.0, 0.0), 0.2)
            row = [f(0.37 * i / 100.0 - 5, 0.93 * i / 100.0 - 5) for i in range(1000)]
            self.assertGreaterEqual(min(row), -1e-9, name)
            self.assertLessEqual(max(row), 1 + 1e-9, name)
            self.assertGreater(max(row) - min(row), 0.5, name)
            # A step would be a jump of 0.5 or more between two points that are 0.01 apart.
            self.assertLess(max(abs(a - b) for a, b in zip(row, row[1:])), 0.25, name)

    def test_the_wave_has_no_sharp_edge(self):
        d = 1e-4
        for x in (0.0, 0.65):  # the top and the bottom
            self.assertLess(abs(sp.saw(x + d, 1.0, 0.1) - sp.saw(x - d, 1.0, 0.1)) / d, 0.01)

    def test_seed_repeats_and_changes_the_shape(self):
        f = [sp.relief_function("maze", 1.0, 0, 1.0, s, (0, 0), 0.2)(2.2, 1.3) for s in (1, 1, 2)]
        self.assertEqual(f[0], f[1])
        self.assertNotEqual(f[0], f[2])

    def test_wave_slope_is_the_real_slope(self):
        w, d = sp.make_waves(5, 2.0), 1e-6
        f, gx, gy = sp.wave_field(w, 0.4, 0.9)
        self.assertAlmostEqual((sp.wave_field(w, 0.4 + d, 0.9)[0] - f) / d, gx, places=4)
        self.assertAlmostEqual((sp.wave_field(w, 0.4, 0.9 + d)[0] - f) / d, gy, places=4)

    def test_fade_goes_from_nothing_to_full(self):
        for name, zero, full in (("left", (0, 2), (10, 2)), ("right", (10, 2), (0, 2)), ("bottom", (5, 0), (5, 4)),
                                 ("top", (5, 4), (5, 0)), ("outside", (10, 2), (5, 2))):
            f = sp.fade_function(name, (0, 0, 10, 4), (5, 2), 1)
            self.assertAlmostEqual(f(*zero), 0.0, msg=name)
            self.assertAlmostEqual(f(*full), 1.0, msg=name)

    def test_refine_keeps_the_area_and_leaves_no_crack(self):
        pts, tris = sheet()
        tris[7:9] = []  # an uneven border
        fine, small = sp.refine(pts, tris, 0.4, 100000)

        def border(ps, ts):
            return sum(math.dist(ps[a][:3], ps[b][:3]) for a, b in sp.border_edges(ts))
        self.assertAlmostEqual(sheet_area(fine, small), sheet_area(pts, tris))
        self.assertAlmostEqual(border(fine, small), border(pts, tris))
        self.assertEqual(max(edge_use(small).values()), 1)
        self.assertLessEqual(max(math.dist(fine[a][:3], fine[b][:3]) for a, b in edge_use(small)), 0.4 + 1e-9)
        self.assertTrue(all(abs(p[0] - p[3]) < 1e-12 for p in fine))
        self.assertIsNone(sp.refine(pts, tris, 0.01, 1000))

    def test_turn_edges_removes_needles(self):
        def worst(ts):
            out = 1.0
            for tri in ts:
                e = sorted(math.dist(pts[tri[k]][:2], pts[tri[k - 1]][:2]) for k in range(3))
                out = min(out, 2 * sheet_area(pts, [tri]) / e[2] ** 2)
            return out
        pts = [(0.0, 0.0, 0.0), (4.0, 0.0, 0.0), (2.0, 0.05, 0.0), (2.0, -1.5, 0.0), (2.0, 1.5, 0.0)]
        tris = [(0, 1, 2), (1, 0, 3), (0, 2, 4), (2, 1, 4)]
        better = sp.turn_edges([p[:2] for p in pts], tris)
        self.assertLess(worst(tris), 0.02)
        self.assertGreater(worst(better), 0.3)
        self.assertAlmostEqual(sheet_area(pts, better), sheet_area(pts, tris))
        self.assertEqual(set(sp.border_edges(better)), set(sp.border_edges(tris)))
        self.assertEqual(max(edge_use(better).values()), 1)

    def test_normals_turn_slowly_at_a_kink(self):
        pts, tris = sheet(20, 20.0)
        bent = [(p[0], p[1], max(0.0, p[0] - 10.0)) for p in pts]
        jump = []
        for rounds in (0, 30):
            n = sp.smooth_normals(bent, tris, rounds)[210:231]
            jump.append(max(math.dist(a, b) for a, b in zip(n, n[1:])))
        self.assertLess(jump[1], 0.4 * jump[0])

    def test_folded_part(self):
        pts, tris = sheet()
        self.assertEqual(sp.folded_part(pts, pts, tris), 0)
        self.assertEqual(sp.folded_part(pts, [(-p[0], p[1], p[2]) for p in pts], tris), 1)


class Holes(unittest.TestCase):
    def test_cell_distance_is_zero_on_the_outline(self):
        for name in sp.CELL_PATTERNS:
            for x, y in sp.cell_outline(name, (0, 0), 2.0, 1.5, 0, 0.3):
                self.assertAlmostEqual(sp.cell_distance(name, x, y, 2.0, 1.5), 0.0, places=9, msg=name)
            self.assertLess(sp.cell_distance(name, 0, 0, 2.0, 1.5), 0)

    def test_cut_and_thicken_give_a_closed_solid_with_the_right_volume(self):
        for name in sp.CELL_PATTERNS:
            cells = [(2.0, 2.0, 1.2), (4.1, 3.9, 0.9)]
            field = sp.cells_field(name, cells, 1.0, 25, 0.75)
            pts, tris = sp.refine(*sheet(), limit=0.15, max_tris=100000,
                                  near=lambda p, q, m, length: abs(field(m[3], m[4])) < length)
            self.assertLess(len(tris), 0.6 * len(sp.refine(*sheet(), limit=0.15, max_tris=100000)[1]))
            cut, left = sp.cut_holes(pts, tris, [field(p[3], p[4]) for p in pts], 0.002)
            hole = sum(sp.outline_area_3d([p + (0.0,) for p in sp.cell_outline(name, (x, y), w, 1.0, 25, 0.02)])
                       for x, y, w in cells)
            self.assertAlmostEqual((36.0 - sheet_area(cut, left)) / hole, 1.0, delta=0.03, msg=name)
            solid, faces = sp.thicken([p[:3] for p in cut], [(0.0, 0.0, 1.0)] * len(cut), left, 0.5)
            use = edge_use(faces)
            self.assertEqual(set(use.values()), {1})
            self.assertTrue(all((b, a) in use for a, b in use))
            volume = sum(sum(u * v for u, v in zip(solid[a], sp.cross_of((0, 0, 0), solid[b], solid[c]))) / 6.0
                         for a, b, c in faces)
            self.assertAlmostEqual(volume, 0.5 * sheet_area(cut, left), places=6)

    def test_narrow_bridges_stay(self):
        for name, spacing, aspect, small in (("circles", 1.1, 1.0, 1.0), ("hexagons", 1.1, 1.0, 1.0),
                                             ("hexagons", 1.15, 1.0, 0.6), ("diamonds", 1.1, 1.0, 1.0),
                                             ("diamonds", 1.25, 1.0, 1.0), ("diamonds", 1.5, 0.3, 1.0)):
            for angle in (0, 17):
                limit = 1.4 * sp.hole_feature(name, 1.0, small, spacing, aspect)
                cells = [c + (small if i % 2 else 1.0,) for i, c in enumerate(sp.lattice(
                    name, spacing, aspect, (0.0, 0.0, 6.0, 6.0), angle)) if all(0.9 < k < 5.1 for k in c)]
                field, snap = sp.cells_field(name, cells, aspect, angle, 0.6), 0.02 * limit / 1.4
                pts, tris = sp.refine(*sheet(), limit=limit, max_tris=400000,
                                      near=lambda p, q, m, length: abs(field(m[3], m[4])) < length)
                tris = sp.turn_edges([p[3:5] for p in pts], tris)
                tris = sp.cut_holes(pts, tris, sp.drop_specks(tris, [field(p[3], p[4]) for p in pts], snap, name, small, aspect),
                                    snap)[1]
                self.assertEqual(sp.pieces_and_loops(tris), (1, len(cells) + 1), (name, spacing, aspect, angle))

    def test_pieces_and_loops(self):
        pts, tris = sheet()
        self.assertEqual(sp.pieces_and_loops(tris), (1, 1))
        self.assertEqual(sp.pieces_and_loops(tris[:28] + tris[30:]), (1, 2))  # one square is open
        self.assertEqual(sp.pieces_and_loops(tris[:12] + tris[24:]), (2, 2))  # one row is gone

    def test_picture_shows_the_shape(self):
        pts, tris = sheet()
        view = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
        data = sp.shaded_png(pts, tris, [view], 80, 60)
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        raw = zlib.decompress(data[41:41 + struct.unpack(">I", data[33:37])[0]])

        def pixel(x, y):
            return raw[y * 241 + 1 + 3 * x:y * 241 + 4 + 3 * x]
        self.assertEqual(pixel(2, 2), b"\x26\x28\x2c")
        self.assertEqual(pixel(40, 30)[0], pixel(40, 30)[1])  # gray = the side with the pattern
        self.assertGreater(pixel(40, 30)[0], 100)


if __name__ == "__main__":
    unittest.main()
