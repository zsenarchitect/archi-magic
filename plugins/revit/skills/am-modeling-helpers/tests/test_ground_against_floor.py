"""Tests for ground_against_floor.py (issue #614).

Acceptance cases from the issue: a rotated survey is caught by the
control fit, and a sloped bank gives two different end values for
one wall. One sample is not a wall reading.
"""

import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
REPO_ROOT = SKILL_DIR.parents[3]
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import ground_against_floor as gaf  # noqa: E402


def rotated_control(deg=7.0, shift=(120.0, -40.0), z_off=2.5, noise=0.0):
    theta = math.radians(deg)
    control = []
    for i, (x, y, z) in enumerate([(0, 0, 10), (30, 0, 11),
                                   (30, 20, 12), (0, 20, 10.5),
                                   (15, 10, 11.2)]):
        mx = math.cos(theta) * x - math.sin(theta) * y + shift[0]
        my = math.sin(theta) * x + math.cos(theta) * y + shift[1]
        if noise and i == 0:
            mx += noise
        control.append({"name": "P%d" % i, "survey": [x, y, z],
                        "model": [mx, my, z + z_off]})
    return control


class FitTest(unittest.TestCase):
    def test_recovers_rotation_shift_and_height_offset(self):
        result = gaf.fit_frame(rotated_control())
        self.assertAlmostEqual(result["rotation_deg"], 7.0, places=6)
        self.assertAlmostEqual(result["shift_m"][0], 120.0, places=6)
        self.assertAlmostEqual(result["shift_m"][1], -40.0, places=6)
        self.assertAlmostEqual(result["height_offset_m"], 2.5, places=6)
        self.assertLess(result["worst_m"], 1e-9)

    def test_identity_assumption_reads_as_large_error(self):
        # Reading survey coordinates as model coordinates (identity
        # frame) is the field error: the offset is large, and only
        # the control fit proves the real frame.
        control = rotated_control()
        offsets = [math.hypot(p["model"][0] - p["survey"][0],
                              p["model"][1] - p["survey"][1])
                   for p in control]
        self.assertGreater(max(offsets), 0.5)
        result = gaf.fit_frame(control)
        self.assertLess(result["worst_m"], 1e-9)

    def test_needs_three_control_points(self):
        with self.assertRaises(ValueError):
            gaf.fit_frame(rotated_control()[:2])


class WallTest(unittest.TestCase):
    def bank_wall(self):
        return {"name": "north", "length_m": 30.0,
                "floor_elevation_m": 100.0, "ground_kind": "natural",
                "samples": [{"at_m": float(a),
                             "height_m": 101.8 + a * (1.1 / 30.0)}
                            for a in range(0, 31, 3)]}

    def test_sloped_bank_gives_two_end_values_and_no_door(self):
        row = gaf.wall_table(self.bank_wall(), 1.5, 0.15)
        self.assertAlmostEqual(row["above_floor_start_m"], 1.8, places=6)
        self.assertAlmostEqual(row["above_floor_end_m"], 2.9, places=6)
        self.assertAlmostEqual(row["above_floor_highest_m"], 2.9, places=6)
        self.assertTrue(row["outside_door"].startswith("no:"))
        self.assertEqual(row["problems"], [])

    def test_flat_ground_at_floor_allows_door(self):
        wall = {"name": "south", "length_m": 12.0,
                "floor_elevation_m": 100.0, "ground_kind": "graded",
                "samples": [{"at_m": float(a), "height_m": 99.98}
                            for a in range(0, 13, 3)]}
        row = gaf.wall_table(wall, 1.5, 0.15)
        self.assertTrue(row["outside_door"].startswith("possible:"))

    def test_one_sample_is_not_a_wall_reading(self):
        wall = self.bank_wall()
        wall["samples"] = wall["samples"][:1]
        row = gaf.wall_table(wall, 1.5, 0.15)
        self.assertTrue(row["problems"])
        self.assertIn("unknown", row["outside_door"])

    def test_wide_gap_is_not_enough_evidence(self):
        wall = self.bank_wall()
        wall["samples"] = [wall["samples"][0], wall["samples"][-1]]
        row = gaf.wall_table(wall, 1.5, 0.15)
        self.assertTrue(any("gap" in p for p in row["problems"]))


class CliTest(unittest.TestCase):
    def run_cli(self, mode, data):
        with tempfile.NamedTemporaryFile(
                "w", suffix=".json", delete=False) as handle:
            json.dump(data, handle)
            path = handle.name
        proc = subprocess.run(
            [sys.executable,
             str(SKILL_DIR / "scripts" / "ground_against_floor.py"),
             mode, path], capture_output=True, text=True)
        return proc.returncode, proc.stdout

    def test_fit_over_limit_stops_with_exit_1(self):
        code, out = self.run_cli(
            "fit", {"control": rotated_control(noise=0.84),
                    "limit_m": 0.05})
        self.assertEqual(code, 1)
        self.assertIn("stop", json.loads(out)["verdict"])

    def test_fit_within_limit_exit_0(self):
        code, out = self.run_cli(
            "fit", {"control": rotated_control(), "limit_m": 0.05})
        self.assertEqual(code, 0)
        self.assertIn("proven", json.loads(out)["verdict"])


class DocGuardTest(unittest.TestCase):
    def test_skill_and_recipe_agree(self):
        skill = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        recipe = (SKILL_DIR / "references" /
                  "ground-against-floor.md").read_text(encoding="utf-8")
        self.assertIn("ground-against-floor.md", skill)
        self.assertIn("ground_against_floor.py", recipe)
        self.assertIn("Level.ProjectElevation", recipe)
        self.assertIn("natural", recipe)
        self.assertIn("graded", recipe)
        access = (REPO_ROOT / "plugins" / "revit" / "skills" / "am-accessibility-plan" /
                  "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("ground-against-floor", access)


if __name__ == "__main__":
    unittest.main()
