# -*- coding: utf-8 -*-
"""Fixture tests for scripts/detail_sheet_plan.py (pure, no Revit).

The fixture mirrors the field session shape with neutral data: five
marks, a neighbour sheet, a 4 x 3 ft title block, about 30 templates
in use. No client, office or project data.
"""
import importlib.util
import json
import math
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "scripts", "detail_sheet_plan.py")
spec = importlib.util.spec_from_file_location("detail_sheet_plan", SCRIPT)
plan_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plan_mod)


def fixture_spec():
    return {
        "marks": [
            {"name": "Detail A", "start": [0, 10], "end": [4, 10],
             "bar_side": [2, 12], "source": "screenshot",
             "bottom_z": 0, "top_z": 9, "depth": 4},
            {"name": "Detail B", "start": [10, 10.4], "end": [14, 10.4],
             "bar_side": [12, 8], "source": "markup",
             "bottom_z": 0, "top_z": 9, "depth": 4},
            {"name": "Detail C", "start": [20, 10], "end": [24, 10],
             "look": [0, 1], "source": "model",
             "bottom_z": 0, "top_z": 9, "depth": 4,
             "flag": "looks redundant; user said all marks"},
            {"name": "Detail D", "start": [30, 10], "end": [34, 10],
             "look": [0, -1], "source": "model",
             "bottom_z": 0, "top_z": 9, "depth": 4},
            {"name": "Detail E", "start": [40, 10], "end": [44, 10],
             "look": [0, 1], "source": "screenshot",
             "bottom_z": 0, "top_z": 9, "depth": 4},
        ],
        "edges": [
            {"start": [0, 10.2], "end": [6, 10.2],
             "label": "floor sketch edge at y=10.2"},
            {"start": [10, 10.0], "end": [16, 10.0],
             "label": "floor sketch edge at y=10.0"},
        ],
        "snap_tolerance_ft": 1.0,
        "detail_types": [
            {"id": 101, "name": "Detail", "family": "Detail"},
            {"id": 102, "name": "Section", "family": "Section"},
        ],
        "template_usage": (
            [{"template": "Detail - Standard", "count": 40},
             {"template": "Detail - Large Scale", "count": 25},
             {"template": "Detail - Enlarged", "count": 25}] +
            [{"template": "Detail - Rare %02d" % i, "count": 1}
             for i in range(27)]),
        "neighbour_sheet": {
            "number": "A-470", "title_block_type_id": 55,
            "series": "A-400", "group": "Details", "order": 12,
            "viewport_type_id": 77, "label_offset": [0.01, 0.01],
            "label_line_length": 0.81},
        "existing_sheet_numbers": ["A-470", "A-471", "A-472", "A-473",
                                   "A-474", "A-480"],
        "title_block_bounds": {"min_x": 0, "min_y": 0, "max_x": 4, "max_y": 3},
        "viewport": {"width": 1.1, "height": 0.7, "gap_x": 0.25,
                     "gap_y": 0.15, "margin": 0.25},
        "plan_marker": {"template": "Finish Plan", "sections_hidden": True,
                        "plans_using_template": 12,
                        "existing_marker_count": 130},
    }


def test_template_top3_counts_and_ties():
    result = plan_mod.template_top3(fixture_spec()["template_usage"])
    assert [t["template"] for t in result["top3"]] == [
        "Detail - Standard", "Detail - Enlarged", "Detail - Large Scale"]
    assert result["templates_seen"] == 30
    assert result["detail_views_counted"] == 117


def test_next_free_sheet_number_skips_taken():
    assert plan_mod.next_free_sheet_number(
        "A-470", ["A-470", "A-471", "A-472"]) == "A-473"
    assert plan_mod.next_free_sheet_number("A470", ["A470"]) == "A471"
    assert plan_mod.next_free_sheet_number("A-099", ["A-099"]) == "A-100"


def test_look_from_bar_side_decides_not_end_order():
    assert plan_mod.look_from_bar_side([0, 0], [4, 0], [2, 3]) == [0, 1, 0]
    # Mirrored head/tail: same bar side, reversed ends, same look.
    assert plan_mod.look_from_bar_side([4, 0], [0, 0], [2, 3]) == [0, 1, 0]
    assert plan_mod.look_from_bar_side([0, 0], [4, 0], [2, -3]) == [0, -1, 0]


def test_detail_box_frame_and_direction_check():
    box = plan_mod.detail_box([0, 10], [4, 10], [0, 1, 0], 0, 9, 4)
    assert box["basis_z"] == [0, 1, 0]          # BasisZ = look
    assert box["basis_y"] == [0, 0, 1]          # up
    assert box["basis_x"] == [-1, 0, 0]         # up x look (right-handed)
    assert box["origin"] == [2, 10, 0]
    assert box["min"] == [-2, 0, 0] and box["max"] == [2, 9, 4]
    # ViewDirection points to the viewer: -look passes, +look fails.
    assert plan_mod.view_direction_ok([0, -1, 0], [0, 1, 0])
    assert not plan_mod.view_direction_ok([0, 1, 0], [0, 1, 0])


def test_snap_cut_to_floor_edge_and_no_edge():
    mark = {"start": [0, 10], "end": [4, 10]}
    edges = [{"start": [0, 10.2], "end": [6, 10.2], "label": "edge"}]
    start, end, edge, shift = plan_mod.snap_cut(mark, edges, 1.0)
    assert edge["label"] == "edge" and abs(shift - 0.2) < 1e-9
    assert start == [0, 10.2] and end == [4, 10.2]
    # A perpendicular edge never snaps a cut.
    start, end, edge, shift = plan_mod.snap_cut(
        mark, [{"start": [2, 8], "end": [2, 12], "label": "cross"}], 1.0)
    assert edge is None and start == [0, 10]


def test_row_scheme_numbers_count_from_right():
    plan = plan_mod.build_plan(fixture_spec())
    numbers = [v["detail_number"] for v in plan["viewports"]]
    # Rows of 2, 2, 1. Bottom row: right is 10, left is 11.
    assert numbers == ["11", "10", "21", "20", "30"]
    temps = [v["temp_number"] for v in plan["viewports"]]
    assert len(set(temps)) == 5 and all(t.startswith("TMP-") for t in temps)


def test_numbering_is_configurable():
    spec = fixture_spec()
    spec["numbering"] = {"scheme": "plain"}
    plan = plan_mod.build_plan(spec)
    assert [v["detail_number"] for v in plan["viewports"]] == \
        ["1", "2", "3", "4", "5"]
    spec["numbering"] = {"scheme": "row", "row_base": 0, "units_start": 1,
                         "count_from": "left"}
    plan = plan_mod.build_plan(spec)
    assert [v["detail_number"] for v in plan["viewports"]] == \
        ["1", "2", "11", "12", "21"]


def test_layout_right_aligned_inside_bounds():
    plan = plan_mod.build_plan(fixture_spec())
    assert all(v["inside"] for v in plan["viewports"])
    # Short top row sits against the right edge, gap on the left.
    top = plan["viewports"][4]
    assert abs(top["center"][0] - (4 - 0.25 - 0.55)) < 1e-9
    assert plan["blocked"] is False


def test_layout_overflow_blocks_and_keeps_every_mark():
    spec = fixture_spec()
    spec["viewport"] = {"width": 1.1, "height": 1.4, "gap_x": 0.25,
                        "gap_y": 0.15, "margin": 0.25}
    plan = plan_mod.build_plan(spec)
    assert plan["blocked"] is True
    assert len(plan["viewports"]) == 5          # flagged, never dropped
    assert any(w["code"] == "outside_title_block" for w in plan["warnings"])


def test_marks_never_dropped_and_flags_say_why():
    plan = plan_mod.build_plan(fixture_spec())
    assert len(plan["marks"]) == 5
    by_name = {m["name"]: m for m in plan["marks"]}
    assert by_name["Detail A"]["snapped_edge"] is not None
    assert any("no transition edge" in f for f in by_name["Detail C"]["flags"])
    assert any("redundant" in f for f in by_name["Detail C"]["flags"])
    assert any("screenshot estimate" in f for f in by_name["Detail E"]["flags"])
    # A snapped screenshot mark is no longer a bare estimate.
    assert not any("screenshot estimate" in f
                   for f in by_name["Detail A"]["flags"])


def test_sheet_from_neighbour_and_detail_type():
    plan = plan_mod.build_plan(fixture_spec())
    assert plan["sheet"]["number"] == "A-475"
    assert plan["sheet"]["title_block_type_id"] == 55
    assert plan["sheet"]["series"] == "A-400"
    assert plan["sheet"]["capture_by"].startswith("sheet name")
    assert plan["detail_type"]["id"] == 101     # Detail family, not Section
    assert plan["viewports"][0]["viewport_type_id"] == 77


def test_plan_marker_filter_blast_radius():
    plan = plan_mod.build_plan(fixture_spec())
    proposal = plan["plan_marker_filter"]
    assert proposal["filter_category"] == "Sections"
    assert proposal["rule"] == "Sheet Number does not equal A-475"
    assert proposal["plans_affected"] == 12
    assert proposal["ask_first"] is True
    spec = fixture_spec()
    spec["plan_marker"]["sections_hidden"] = False
    assert plan_mod.build_plan(spec)["plan_marker_filter"] is None


def test_missing_neighbour_blocks():
    spec = fixture_spec()
    spec["neighbour_sheet"] = {}
    plan = plan_mod.build_plan(spec)
    assert plan["blocked"] is True
    assert any(w["code"] == "no_neighbour" for w in plan["warnings"])


def test_cli_plan_round_trip(tmp_path):
    spec_path = tmp_path / "spec.json"
    out_path = tmp_path / "plan.json"
    spec_path.write_text(json.dumps(fixture_spec()), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, SCRIPT, "plan", "--spec", str(spec_path),
         "--out", str(out_path)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "PLAN READY" in proc.stdout
    plan = json.loads(out_path.read_text(encoding="utf-8"))
    assert plan["sheet"]["number"] == "A-475"
    assert math.isclose(plan["marks"][0]["start"][1], 10.2)
