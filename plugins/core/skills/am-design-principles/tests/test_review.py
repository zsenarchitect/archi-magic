"""Tests for plugins/core/skills/am-design-principles/scripts/review.py.

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
"""

import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
SPEC = importlib.util.spec_from_file_location(
    "review", SKILL_DIR / "scripts" / "review.py")
review = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(review)

PASS_LAYOUT = {
    "organization": "centralized",
    "path_configuration": "radial",
    "spaces": [
        {"id": "hall", "area_m2": 240, "width_m": 16, "depth_m": 15},
        {"id": "gallery", "area_m2": 120, "width_m": 8, "depth_m": 15},
    ],
    "circulation": {
        "nodes": [
            {"id": "entry", "kind": "entry", "width_m": 3.6},
            {"id": "hall", "width_m": 3.6},
            {"id": "a", "kind": "terminal", "width_m": 1.8},
            {"id": "b", "kind": "terminal", "width_m": 1.8},
            {"id": "c", "kind": "terminal", "width_m": 1.8},
        ],
        "edges": [["entry", "hall"], ["hall", "a"], ["hall", "b"],
                  ["hall", "c"]],
    },
    "symmetry": {
        "type": "bilateral",
        "axis": {"orientation": "vertical", "position_m": 0},
        "elements": [
            {"id": "w1", "x_m": -2, "y_m": 1}, {"id": "w2", "x_m": 2, "y_m": 1},
            {"id": "w3", "x_m": -3, "y_m": 4}, {"id": "w4", "x_m": 3, "y_m": 4},
        ],
    },
    "rhythm": {"positions_m": [0, 3, 6, 9, 12]},
    "grid": {"module_m": 1.5, "dimensions_m": [3.0, 4.5, 6.0]},
    "proportion": {
        "golden_rectangles": [{"id": "facade", "length_m": 16.18,
                               "width_m": 10.0}],
        "order": {"name": "doric", "column_height_m": 8.0,
                  "column_diameter_m": 1.0, "entablature_m": 2.0,
                  "pedestal_m": 2.667},
        "modulor_dimensions_cm": [70, 113, 183, 226],
    },
    "materials": {"panels": [{"id": "p1", "size_m": 1.2, "stock_m": 3.6},
                             {"id": "p2", "size_m": 0.9, "stock_m": 3.6}]},
    "structure": {
        "columns": [{"id": "C1", "x_m": 0, "y_m": 0}],
        "door_clear_zones": [{"id": "D1", "x_m": 5, "y_m": 5,
                              "radius_m": 1.0}],
    },
    "stairs": [{"id": "S1", "riser_mm": 165, "tread_mm": 280,
                "headroom_m": 2.2, "width_m": 1.4, "risers_in_flight": 12}],
    "ramps": [{"id": "R1", "length_m": 12.0, "rise_m": 0.9,
               "landings": 1, "handrail": True}],
    "drawing": {
        "layers": [
            {"name": "A-WALL", "role": "cut", "lineweight_mm": 0.5,
             "linetype": "continuous", "meaning": "visible"},
            {"name": "A-DOOR", "role": "visible", "lineweight_mm": 0.35,
             "linetype": "continuous", "meaning": "visible"},
            {"name": "A-HIDN", "role": "hidden", "lineweight_mm": 0.25,
             "linetype": "dashed", "meaning": "hidden"},
            {"name": "A-PATT", "role": "texture", "lineweight_mm": 0.13,
             "linetype": "dotted", "meaning": "texture"},
        ],
        "sheets": [{"id": "A101", "kind": "floor_plan", "title": "Level 1",
                    "scale": "1:100", "north_point": True, "grid": True,
                    "levels": True, "dimensions": True}],
    },
    "terminology": {"registered": ["axis", "datum", "bay"],
                    "used": ["axis", "datum"]},
    "interior": {
        "passages": [
            {"id": "P1", "kind": "main", "clear_width_m": 1.5},
            {"id": "P2", "kind": "accessible", "clear_width_m": 1.0},
        ],
        "turning_circles": [{"id": "T1", "diameter_m": 1.5,
                             "clear": True}],
        "furniture_clearances": [
            {"id": "F1", "kind": "chair_pullout", "clear_m": 0.9},
            {"id": "F2", "kind": "walk_behind_seated", "clear_m": 1.0},
            {"id": "F3", "kind": "bed_side", "clear_m": 0.7},
        ],
    },
}


def statuses(data):
    return {r["rule_id"]: r["status"] for r in review.review(data)["results"]}


class ReviewPassTest(unittest.TestCase):
    def test_full_layout_passes_all_scripted_rules(self):
        report = review.review(copy.deepcopy(PASS_LAYOUT))
        self.assertEqual(len(report["results"]), 19)
        self.assertEqual(report["summary"],
                         {"pass": 19, "warn": 0, "fail": 0, "unknown": 0})

    def test_empty_input_is_unknown_never_pass(self):
        report = review.review({})
        self.assertEqual(report["summary"]["unknown"], 19)
        self.assertEqual(report["summary"]["pass"], 0)

    def test_eighteen_checks_cover_nineteen_rule_ids(self):
        self.assertEqual(len(review.CHECKS), 18)
        ids = [r["rule_id"] for r in review.review({})["results"]]
        self.assertEqual(len(set(ids)), 19)


class ReviewFailTest(unittest.TestCase):
    def mutate(self, fn):
        data = copy.deepcopy(PASS_LAYOUT)
        fn(data)
        return statuses(data)

    def test_symmetry_break_fails(self):
        def one_break(d):
            d["symmetry"]["elements"] = [
                {"id": "e%d" % i, "x_m": x, "y_m": y}
                for i, (x, y) in enumerate(
                    [(-1, 0), (1, 0), (-2, 1), (2, 1), (-3, 2), (3, 2),
                     (-4, 3), (4, 3), (-5, 4)])]  # last has no partner
        self.assertEqual(self.mutate(one_break)["ORD-03"], "warn")
        got = self.mutate(lambda d: d["symmetry"].update(
            axis={"orientation": "vertical", "position_m": 5}))
        self.assertEqual(got["ORD-03"], "fail")

    def test_irregular_rhythm_fails_and_abab_passes(self):
        got = self.mutate(lambda d: d["rhythm"].update(
            positions_m=[0, 2, 7, 8, 15]))
        self.assertEqual(got["ORD-08"], "fail")
        got = self.mutate(lambda d: d["rhythm"].update(
            positions_m=[0, 3, 4, 7, 8, 11]))
        self.assertEqual(got["ORD-08"], "pass")

    def test_off_module_grid_fails(self):
        got = self.mutate(lambda d: d["grid"].update(
            dimensions_m=[3.2, 4.7, 6.1]))
        self.assertEqual(got["ORG-06"], "fail")

    def test_disconnected_graph_fails_congruence(self):
        def break_graph(d):
            d["circulation"]["edges"] = [["entry", "hall"]]
        got = self.mutate(break_graph)
        self.assertEqual(got["ORG-11"], "fail")
        self.assertEqual(got["CIR-04"], "fail")

    def test_uniform_path_width_warns(self):
        def flatten(d):
            for node in d["circulation"]["nodes"]:
                node["width_m"] = 1.8
        self.assertEqual(self.mutate(flatten)["CIR-05"], "warn")

    def test_false_golden_claim_fails(self):
        got = self.mutate(lambda d: d["proportion"].update(
            golden_rectangles=[{"id": "x", "length_m": 20, "width_m": 10}]))
        self.assertEqual(got["PRO-02"], "fail")

    def test_wrong_order_ratio_fails(self):
        got = self.mutate(lambda d: d["proportion"]["order"].update(
            column_height_m=10.0))  # 10D claimed as doric (8D)
        self.assertEqual(got["PRO-04"], "fail")

    def test_off_series_modulor_fails(self):
        got = self.mutate(lambda d: d["proportion"].update(
            modulor_dimensions_cm=[100, 200]))
        self.assertEqual(got["PRO-05"], "fail")

    def test_oversize_panel_fails(self):
        got = self.mutate(lambda d: d["materials"].update(
            panels=[{"id": "p", "size_m": 4.0, "stock_m": 3.6}]))
        self.assertEqual(got["PRO-08"], "fail")

    def test_column_in_door_zone_fails(self):
        got = self.mutate(lambda d: d["structure"].update(
            columns=[{"id": "C9", "x_m": 5.2, "y_m": 5.0}]))
        self.assertEqual(got["CON-03"], "fail")

    def test_bad_stair_and_steep_ramp_fail(self):
        got = self.mutate(lambda d: d["stairs"][0].update(
            riser_mm=200, tread_mm=220, headroom_m=1.9))
        self.assertEqual(got["CON-06"], "fail")
        got = self.mutate(lambda d: d["ramps"][0].update(
            length_m=6.0, rise_m=0.9))
        self.assertEqual(got["CON-07"], "fail")

    def test_flat_line_weights_and_linetype_conflict_fail(self):
        def flatten(d):
            for layer in d["drawing"]["layers"]:
                layer["lineweight_mm"] = 0.25
        self.assertEqual(self.mutate(flatten)["GRA-01"], "fail")
        got = self.mutate(lambda d: d["drawing"]["layers"][2].update(
            meaning="demolition", linetype="continuous"))
        self.assertEqual(got["GRA-03"], "fail")

    def test_sheet_without_scale_fails(self):
        got = self.mutate(lambda d: d["drawing"]["sheets"][0].pop("scale"))
        self.assertEqual(got["GRA-06"], "fail")

    def test_narrow_passage_and_blocked_turning_circle_fail(self):
        got = self.mutate(lambda d: d["interior"].update(
            passages=[{"id": "P9", "kind": "main", "clear_width_m": 0.7}]))
        self.assertEqual(got["INT-02"], "fail")
        got = self.mutate(lambda d: d["interior"]["passages"][0].update(
            clear_width_m=1.0))
        self.assertEqual(got["INT-02"], "warn")
        got = self.mutate(lambda d: d["interior"].update(
            turning_circles=[{"id": "T9", "diameter_m": 1.5,
                              "clear": False}]))
        self.assertEqual(got["INT-02"], "fail")

    def test_tight_furniture_clearance_fails(self):
        got = self.mutate(lambda d: d["interior"].update(
            furniture_clearances=[
                {"id": "F9", "kind": "chair_pullout", "clear_m": 0.4}]))
        self.assertEqual(got["INT-14"], "fail")
        got = self.mutate(lambda d: d["interior"].update(
            furniture_clearances=[
                {"id": "F8", "kind": "bed_side", "clear_m": 0.5}]))
        self.assertEqual(got["INT-14"], "warn")

    def test_unregistered_terms_fail(self):
        got = self.mutate(lambda d: d["terminology"].update(
            used=["axis", "datum", "poche", "enfilade", "parti"]))
        self.assertEqual(got["TAX-08"], "fail")


class ThresholdOverrideTest(unittest.TestCase):
    def test_override_changes_verdict(self):
        data = copy.deepcopy(PASS_LAYOUT)
        data["proportion"]["golden_rectangles"] = [
            {"id": "x", "length_m": 16.6, "width_m": 10.0}]  # about 2.6% off
        self.assertEqual(statuses(data)["PRO-02"], "pass")
        data["thresholds"] = {"PRO-02": {"pass_deviation_pct": 1.0,
                                         "warn_deviation_pct": 2.0}}
        self.assertEqual(statuses(data)["PRO-02"], "fail")


class CliTest(unittest.TestCase):
    def run_cli(self, payload):
        with tempfile.NamedTemporaryFile(
                "w", suffix=".json", delete=False, encoding="utf-8") as fh:
            fh.write(payload)
            path = fh.name
        return subprocess.run(
            [sys.executable, str(SKILL_DIR / "scripts" / "review.py"), path],
            capture_output=True, text=True)

    def test_cli_pass_exit_zero_and_json_shape(self):
        proc = self.run_cli(json.dumps(PASS_LAYOUT))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(report["summary"]["pass"], 19)
        for item in report["results"]:
            self.assertIn(item["status"],
                          ("pass", "warn", "fail", "unknown"))
            self.assertIn("evidence", item)
            self.assertTrue(item["message"])

    def test_cli_fail_exit_one_and_bad_input_exit_two(self):
        bad = copy.deepcopy(PASS_LAYOUT)
        bad["stairs"][0]["riser_mm"] = 220
        self.assertEqual(self.run_cli(json.dumps(bad)).returncode, 1)
        self.assertEqual(self.run_cli("{not json").returncode, 2)
        self.assertEqual(self.run_cli("[1, 2]").returncode, 2)


if __name__ == "__main__":
    unittest.main()
