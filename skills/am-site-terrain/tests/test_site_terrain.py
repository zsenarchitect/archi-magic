"""Tests for am-site-terrain scripts/site_terrain.py.

Synthetic grids only: a small ESRI ASCII grid and a small SRTM .hgt
tile built in a temp folder. One test feeds the output into
am-blender-model's validator and planner, so the two skills agree on
the terrain object shape.

Run with pytest (as CI does) or the standard library:
    python -m unittest discover -s tests -v
"""

import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
REPO_ROOT = SKILL_DIR.parents[1]
sys.path.insert(0, str(SKILL_DIR / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "skills" / "am-blender-model" / "scripts"))

import site_terrain as st  # noqa: E402
import blender_model as bm  # noqa: E402

ASC = """ncols 4
nrows 3
xllcorner 0
yllcorner 0
cellsize 10
NODATA_value -9999
30 31 32 33
20 -9999 22 23
10 11 12 13
"""


def write(path, data, binary=False):
    mode = "wb" if binary else "w"
    with open(path, mode) as handle:
        handle.write(data)
    return str(path)


class AscTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.asc = write(Path(self.tmp.name) / "site.asc", ASC)

    def test_read_and_stats(self):
        grid = st.read_grid(self.asc)
        self.assertEqual(grid["cell_size"], 10.0)
        self.assertIsNone(grid["heights"][1][1])
        info = st.stats(grid)
        self.assertEqual((info["rows"], info["cols"]), (3, 4))
        self.assertEqual(info["nodata_cells"], 1)
        self.assertEqual(info["height_min_m"], 10.0)
        self.assertEqual(info["height_max_m"], 33.0)
        self.assertEqual(info["extent_m"], [30.0, 20.0])

    def test_degree_cellsize_refused(self):
        bad = write(Path(self.tmp.name) / "deg.asc",
                    ASC.replace("cellsize 10", "cellsize 0.000277"))
        with self.assertRaises(st.InputError):
            st.read_grid(bad)

    def test_body_count_mismatch_refused(self):
        bad = write(Path(self.tmp.name) / "short.asc",
                    ASC.replace("10 11 12 13", "10 11 12"))
        with self.assertRaises(st.InputError):
            st.read_grid(bad)

    def test_crop_and_bounds(self):
        grid = st.crop(st.read_grid(self.asc), "0:2,1:4")
        self.assertEqual(grid["heights"], [[31.0, 32.0, 33.0],
                                           [None, 22.0, 23.0]])
        with self.assertRaises(st.InputError):
            st.crop(st.read_grid(self.asc), "0:9,0:2")

    def test_fill_nodata_from_neighbour(self):
        grid, filled = st.fill_nodata(st.read_grid(self.asc))
        self.assertEqual(filled, 1)
        self.assertIn(grid["heights"][1][1], (31.0, 20.0, 22.0, 11.0))

    def test_all_nodata_refused(self):
        grid = {"heights": [[None, None], [None, None]],
                "cell_size": 10.0, "source": "test", "warnings": []}
        with self.assertRaises(st.InputError):
            st.fill_nodata(grid)


class HgtTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        values = [100, 101, 102, 90, -32768, 92, 80, 81, 82]
        self.hgt = write(Path(self.tmp.name) / "tile.hgt",
                         struct.pack(">9h", *values), binary=True)

    def test_read_square_and_void(self):
        grid = st.read_grid(self.hgt)
        self.assertEqual(grid["heights"][0], [100.0, 101.0, 102.0])
        self.assertIsNone(grid["heights"][1][1])
        self.assertIsNone(grid["cell_size"])  # unknown side: no guess

    def test_non_square_refused(self):
        bad = write(Path(self.tmp.name) / "bad.hgt",
                    struct.pack(">5h", 1, 2, 3, 4, 5), binary=True)
        with self.assertRaises(st.InputError):
            st.read_grid(bad)


class ShapeTest(unittest.TestCase):
    def test_downsample_keeps_edges_and_grows_cell(self):
        grid = {"heights": [[float(r * 10 + c) for c in range(9)]
                            for r in range(9)],
                "cell_size": 10.0, "source": "test", "warnings": []}
        small, stride = st.downsample(grid, 5)
        self.assertEqual(stride, 2)
        self.assertEqual(len(small["heights"]), 5)
        self.assertEqual(small["heights"][-1][-1], 88.0)
        self.assertEqual(small["cell_size"], 20.0)

    def test_obj_counts(self):
        obj = {"name": "Terrain", "kind": "terrain", "origin": [0, 0],
               "cell_size": 10.0, "z_offset": 0.0,
               "heights": [[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]]}
        text = st.obj_text(obj)
        self.assertEqual(text.count("\nv "), 6)
        self.assertEqual(text.count("\nf "), 2)


class ConvertCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.asc = write(Path(self.tmp.name) / "site.asc", ASC)

    def test_convert_spec_feeds_blender_model(self):
        spec_out = str(Path(self.tmp.name) / "model.json")
        rc = st.main(["convert", "--file", self.asc,
                      "--spec-out", spec_out, "--origin=-15,-10"])
        self.assertEqual(rc, 0)
        spec = json.loads(Path(spec_out).read_text(encoding="utf-8"))
        plan = bm.plan_spec(bm.validate_spec(spec))
        self.assertEqual(plan["object_count"], 1)
        # 4 cols x 10 m, 3 rows x 10 m, heights 10..33 with one fill.
        self.assertEqual(plan["bounds"]["size"][:2], [30.0, 20.0])
        self.assertEqual(plan["bounds"]["min"][2], 10.0)
        self.assertEqual(plan["bounds"]["max"][2], 33.0)

    def test_never_overwrites(self):
        out = str(Path(self.tmp.name) / "terrain.json")
        self.assertEqual(st.main(["convert", "--file", self.asc,
                                  "--out", out]), 0)
        self.assertEqual(st.main(["convert", "--file", self.asc,
                                  "--out", out]), 3)

    def test_nodata_fail_mode(self):
        out = str(Path(self.tmp.name) / "terrain.json")
        rc = st.main(["convert", "--file", self.asc, "--out", out,
                      "--nodata", "fail"])
        self.assertEqual(rc, 2)
        self.assertFalse(Path(out).exists())

    def test_unknown_extension_refused(self):
        tif = write(Path(self.tmp.name) / "site.tif", "not a grid")
        self.assertEqual(st.main(["info", "--file", tif]), 2)


class BlenderTerrainKindTest(unittest.TestCase):
    def spec(self, heights):
        return {"name": "T", "objects": [
            {"name": "Terrain", "kind": "terrain", "origin": [0, 0],
             "cell_size": 10, "heights": heights}]}

    def test_plan_mesh_faces_and_bounds(self):
        plan = bm.plan_spec(bm.validate_spec(
            self.spec([[30, 31], [10, 11]])))
        prim = plan["primitives"][0]
        self.assertEqual(len(prim["vertices"]), 4)
        self.assertEqual(len(prim["faces"]), 1)
        # Row 0 is north: its y is one cell above the origin row.
        self.assertEqual(plan["bounds"]["size"], [10.0, 10.0, 21.0])

    def test_ragged_rows_refused(self):
        with self.assertRaises(bm.SpecError):
            bm.validate_spec(self.spec([[1, 2, 3], [4, 5]]))

    def test_oversize_grid_refused(self):
        big = [[0.0] * 3 for _ in range(bm.MAX_TERRAIN_DIM + 1)]
        with self.assertRaises(bm.SpecError):
            bm.validate_spec(self.spec(big))


if __name__ == "__main__":
    unittest.main()
