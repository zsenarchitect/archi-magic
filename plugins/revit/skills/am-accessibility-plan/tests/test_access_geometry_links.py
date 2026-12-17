"""Corridor width, door clearance, lifts and ramps as route edges. No Revit needed."""
import copy
import json
import math
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parents[1] / "scripts"
FIXTURES = Path(__file__).parent / "fixtures"
sys.path.insert(0, str(SCRIPTS))

import accessibility_checks as ac  # noqa: E402


@pytest.fixture()
def data():
    return json.loads((FIXTURES / "plan_geometry.json").read_text(encoding="utf-8"))


@pytest.fixture()
def cfg():
    return ac.load_config()


def rect(x0, y0, x1, y1):
    return {"outer": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], "inner": []}


def by_number(rows, level=None):
    return dict((r["number"], r) for r in rows if level is None or r.get("level") == level)


# ---- corridor width -------------------------------------------------------

def test_corridor_width_of_a_rectangle():
    found = ac.corridor_width(rect(0, 0, 30, 4))
    assert found["width_ft"] == pytest.approx(4.0)


def test_corridor_width_does_not_depend_on_the_loop_direction():
    boundary = rect(0, 0, 30, 4)
    boundary["outer"].reverse()
    assert ac.corridor_width(boundary)["width_ft"] == pytest.approx(4.0)


def test_corridor_width_of_a_rotated_rectangle():
    angle = math.radians(30)
    pts = [[x * math.cos(angle) - y * math.sin(angle), x * math.sin(angle) + y * math.cos(angle)]
           for x, y in [(0, 0), (30, 0), (30, 4), (0, 4)]]
    found = ac.corridor_width({"outer": pts, "inner": []})
    assert found["width_ft"] == pytest.approx(4.0, abs=1e-6)


def test_corridor_width_of_an_l_shape():
    l_shape = {"outer": [[0, 0], [10, 0], [10, 4], [4, 4], [4, 10], [0, 10]], "inner": []}
    assert ac.corridor_width(l_shape)["width_ft"] == pytest.approx(4.0)


def test_corridor_width_with_a_column_hole():
    boundary = rect(0, 0, 30, 6)
    assert ac.corridor_width(boundary)["width_ft"] == pytest.approx(6.0)
    boundary["inner"] = [[[10, 2], [11, 2], [11, 3], [10, 3]]]  # a 1 ft column, 2 ft from the wall
    assert ac.corridor_width(boundary)["width_ft"] == pytest.approx(2.0)


def test_corridor_width_unknown_without_a_usable_boundary():
    assert ac.corridor_width({"outer": [[0, 0], [1, 1]], "inner": []}) is None
    assert ac.corridor_width(None) is None


def test_corridor_rows_pass_fail_unknown(data, cfg):
    rows = by_number(ac.corridor_widths(data["rooms"], cfg))
    assert sorted(rows) == ["101", "102", "105", "201"]  # the name regex picks them
    assert rows["102"]["status"] == "PASS" and rows["102"]["width_in"] == 48.0
    assert rows["201"]["status"] == "FAIL" and rows["201"]["width_in"] == 42.0
    assert rows["105"]["status"] == "UNKNOWN" and "boundary" in rows["105"]["reason"]


def test_corridor_threshold_and_regex_come_from_the_config(data, cfg):
    cfg["corridor_min_width_in"] = 40
    cfg["corridor_name_regex"] = "hall"
    rows = ac.corridor_widths(data["rooms"], cfg)
    assert [(r["number"], r["status"]) for r in rows] == [("201", "PASS")]


# ---- polygon tests ---------------------------------------------------------

def test_point_in_room_treats_inner_loops_as_holes():
    boundary = rect(0, 0, 10, 10)
    boundary["inner"] = [[[4, 4], [6, 4], [6, 6], [4, 6]]]
    assert ac.point_in_room((2, 2), boundary)
    assert not ac.point_in_room((5, 5), boundary)
    assert ac.point_in_room((4, 5), boundary, 0.01)  # on the hole edge
    assert not ac.point_in_room((11, 5), boundary, 0.01)


def test_rectangle_inside_outside_and_over_a_column():
    boundary = rect(0, 0, 20, 10)
    args = ((1.0, 1.0), (1.0, 0.0), (0.0, 1.0))
    assert ac.rect_in_room(*args, 0, 5, 0, 5, boundary, 0.05)[0]
    assert not ac.rect_in_room(*args, 0, 5, 0, 12, boundary, 0.05)[0]
    boundary["inner"] = [[[3, 3], [4, 3], [4, 4], [3, 4]]]  # column inside the rectangle
    ok, why = ac.rect_in_room(*args, 0, 5, 0, 5, boundary, 0.05)
    assert not ok and why


# ---- door clearance --------------------------------------------------------

def clearance(data, cfg):
    return by_number(ac.door_clearances(data["doors"], data["rooms"], cfg), None) if False else \
        dict((r["mark"], r) for r in ac.door_clearances(data["doors"], data["rooms"], cfg))


def test_clearance_pass_and_fail_per_side(data, cfg):
    rows = clearance(data, cfg)
    assert rows["D1"]["pull"]["status"] == "FAIL"   # 4.5 ft wide rectangle in a 4 ft corridor
    assert rows["D1"]["push"]["status"] == "PASS"   # lobby side
    assert rows["D1"]["status"] == "FAIL"
    assert rows["D2"]["pull"]["status"] == "PASS"   # office side
    assert rows["D2"]["push"]["status"] == "FAIL"   # 4 ft deep in a 4 ft corridor, plus wall


def test_clearance_passes_when_both_sides_fit(data, cfg):
    cfg["push_side_depth_in"] = 24
    assert clearance(data, cfg)["D2"]["status"] == "PASS"


def test_clearance_flipped_door_changes_the_latch_side(data, cfg):
    cfg["push_side_depth_in"] = 24
    flipped = copy.deepcopy(data)
    for d in flipped["doors"]:
        if d["mark"] == "D2":
            d["hand"] = [-1.0, 0.0]  # hand flipped: the latch side runs into the office wall
            d["hand_flipped"] = True
    rows = clearance(flipped, cfg)
    assert rows["D2"]["pull"]["status"] == "FAIL"
    assert rows["D2"]["status"] == "FAIL"


def test_clearance_facing_flip_swaps_pull_and_push(data, cfg):
    cfg["push_side_depth_in"] = 24
    flipped = copy.deepcopy(data)
    for d in flipped["doors"]:
        if d["mark"] == "D1":
            d["facing"] = [-1.0, 0.0]
            d["facing_flipped"] = True
    rows = clearance(flipped, cfg)
    assert rows["D1"]["pull"]["room"] == "101" and rows["D1"]["pull"]["status"] == "PASS"
    assert rows["D1"]["push"]["room"] == "102"


def test_clearance_convention_comes_from_the_config(data, cfg):
    cfg["door_swing_toward_facing"] = False
    rows = clearance(data, cfg)
    assert rows["D1"]["pull"]["room"] == "101" and rows["D1"]["pull"]["depth_in"] == 60


def test_clearance_unknown_when_room_or_orientation_is_missing(data, cfg):
    rows = clearance(data, cfg)
    assert rows["D3"]["status"] == "UNKNOWN"      # the toilet has no boundary
    assert "boundary" in rows["D3"]["pull"]["reason"]
    assert rows["D3"]["push"]["status"] == "PASS"
    assert rows["D4"]["status"] == "UNKNOWN"      # nothing on the outside
    assert rows["D4"]["pull"]["status"] == "PASS" and rows["D4"]["push"]["status"] == "UNKNOWN"
    assert rows["D8"]["status"] == "UNKNOWN" and "orientation" in rows["D8"]["reason"]


def test_clearance_unknown_without_width_and_excluded_for_revolving(data, cfg):
    odd = copy.deepcopy(data)
    for d in odd["doors"]:
        if d["mark"] == "D1":
            d["width_in"] = None
        if d["mark"] == "D2":
            d["family"] = "Revolving_Door"
    rows = clearance(odd, cfg)
    assert rows["D1"]["status"] == "UNKNOWN" and "width" in rows["D1"]["reason"]
    assert rows["D2"]["status"] == "EXCLUDED"


def wall_rooms(boundary_b=None):
    """Two rooms with a 12 in wall between their faces (x=0 and x=1)."""
    return [{"id": 1, "number": "101", "name": "LOBBY", "level": "Level 1",
             "boundary": rect(-20, -10, 0, 10)},
            {"id": 2, "number": "102", "name": "OFFICE", "level": "Level 1",
             "boundary": boundary_b or rect(1, -10, 21, 10)}]


def wall_door(host_width_in):
    return {"id": 1, "mark": "D1", "level": "Level 1", "family": "Swing_Single",
            "type": "36 x 84", "width_in": 36.0, "from_room": 1, "to_room": 2,
            "location": [0.5, 0.0], "facing": [1.0, 0.0], "hand": [0.0, 1.0],
            "host_width_in": host_width_in}


def test_clearance_box_starts_at_the_wall_face_not_half_the_host(cfg):
    # Field finding (issue #430): 90 of 154 boxes started inside a curtain-wall mullion
    # or a wall. Half the host thickness (here the 8 in default, or a thin curtain
    # panel) is not the face of a 12 in wall. The start moves out to the boundary.
    for host in (None, 4.0):
        row = ac.door_clearances([wall_door(host)], wall_rooms(), cfg)[0]
        assert row["pull"]["status"] == "PASS" and row["push"]["status"] == "PASS"
        assert row["pull"]["start_from_door_in"] == 6.0
        assert row["pull"]["start_moved_to_wall_face"] is True
        assert min(p[0] for p in row["pull"]["corners"]) == 1.0   # the wall face
        assert max(p[0] for p in row["pull"]["corners"]) == 6.0   # full 60 in depth kept
        assert max(p[0] for p in row["push"]["corners"]) == 0.0   # the other face


def test_clearance_box_start_never_moves_into_the_wall(cfg):
    # A boundary at the wall center line must not pull the start in from half the
    # host thickness: the box would start inside the wall.
    rooms = wall_rooms(rect(0.5, -10, 20.5, 10))
    rooms[0]["boundary"] = rect(-20, -10, 0.5, 10)
    row = ac.door_clearances([wall_door(12.0)], rooms, cfg)[0]
    assert row["pull"]["start_from_door_in"] == 6.0
    assert row["pull"]["start_moved_to_wall_face"] is False
    assert min(p[0] for p in row["pull"]["corners"]) == 1.0


def test_clearance_box_that_still_overlaps_a_wall_is_named(cfg):
    # A wall jog beside the opening: the center starts at the face, the latch end of
    # the start edge still lies in the jog.
    jog = {"outer": [[1, -10], [21, -10], [21, 10], [1, 10], [1, 2], [1.5, 2],
                     [1.5, 0.8], [1, 0.8]], "inner": []}
    row = ac.door_clearances([wall_door(None)], wall_rooms(jog), cfg)[0]
    assert row["pull"]["status"] == "FAIL"
    assert row["pull"]["overlaps_wall"] is True
    assert "still overlaps a wall at its start edge" in row["pull"]["reason"]
    assert row["push"]["overlaps_wall"] is False


def test_clearance_box_too_wide_for_the_room_is_not_a_wall_overlap(data, cfg):
    row = clearance(data, cfg)["D1"]     # 4.5 ft wide rectangle in a 4 ft corridor
    assert row["pull"]["status"] == "FAIL" and row["pull"]["overlaps_wall"] is False


# ---- lifts and ramps in the route -----------------------------------------

def route_rows(data, cfg, links=None, start="101"):
    result = ac.run_checks(data, cfg, level=["Level 1", "Level 2"], start_tokens=[start], user_links=links)
    return result, dict((r["number"] + "@" + r["level"], r) for r in result["routes"])


def test_route_through_a_ramp(data, cfg):
    result, rows = route_rows(data, cfg)
    row = rows["202@Level 2"]
    assert row["status"] == "REACHABLE" and row["doors"] == []
    assert row["links"] and row["links"][0].startswith("ramp Ramp A")
    assert rows["201@Level 2"]["doors"] == ["D7"] and rows["201@Level 2"]["links"] == row["links"]
    assert result["ramps"][0]["joined"] is True and result["ramps"][0]["status"] == "PASS"


def test_ramp_slope_fail_blocks_the_route(data, cfg):
    data["ramps"][0]["slope"] = 0.1
    result, rows = route_rows(data, cfg)
    assert result["ramps"][0]["status"] == "FAIL"
    assert rows["202@Level 2"]["status"] == "BLOCKED"
    assert rows["202@Level 2"]["links"][0].startswith("ramp Ramp A")


def test_ramp_without_slope_is_unknown(data, cfg):
    data["ramps"][0]["slope"] = None
    result, rows = route_rows(data, cfg)
    assert result["ramps"][0]["status"] == "UNKNOWN"
    assert rows["202@Level 2"]["status"] == "BLOCKED"
    cfg["unknown_slope_passes"] = True
    assert route_rows(data, cfg)[1]["202@Level 2"]["status"] == "REACHABLE"


def test_ramp_slope_limit_comes_from_the_config(data, cfg):
    data["ramps"][0]["slope"] = 0.1
    cfg["ramp_max_slope"] = 0.125
    assert route_rows(data, cfg)[1]["202@Level 2"]["status"] == "REACHABLE"


def test_ramp_with_ends_in_no_room_is_not_joined(data, cfg):
    data["ramps"][0]["ends"] = [[8.0, 6.0], [500.0, 6.0]]
    result, rows = route_rows(data, cfg)
    assert result["ramps"][0]["joined"] is False and "high end" in result["ramps"][0]["reason"]
    assert rows["202@Level 2"]["status"] == "NO_ROUTE"


def test_lift_suggestion_is_not_used_when_auto_link_is_off(data, cfg):
    data["ramps"] = []
    result, rows = route_rows(data, cfg)
    assert rows["201@Level 2"]["status"] == "NO_ROUTE"
    assert len(result["lift_suggestions"]) == 1
    assert result["lift_suggestions"][0]["used"] is False
    assert result["links"] == []
    assert "NOT used in the route" in ac.format_report(result, cfg)


def test_lift_suggestion_is_used_when_auto_link_is_on(data, cfg):
    data["ramps"] = []
    cfg["auto_link_lifts"] = True
    result, rows = route_rows(data, cfg)
    row = rows["201@Level 2"]
    assert row["status"] == "REACHABLE" and row["doors"] == ["D1", "D5", "D6"]
    assert len(row["links"]) == 1 and row["links"][0].startswith("lift E1")
    assert result["lift_suggestions"][0]["used"] is True


def test_route_through_a_user_link(data, cfg):
    data["ramps"] = []
    result, rows = route_rows(data, cfg, links=["E1@Level 1=E1@Level 2"])
    row = rows["202@Level 2"]
    assert row["status"] == "REACHABLE"
    assert row["links"] == ["link E1 / E1 (command line)"]
    assert result["lift_suggestions"][0]["used"] is False  # the user link made the route, not the suggestion
    assert "link E1 / E1" in ac.format_report(result, cfg)


def test_user_link_by_room_name_and_extra_links_in_the_config(data, cfg):
    data["ramps"] = []
    cfg["extra_links"] = [{"from": "elevator 1@Level 1", "to": "elevator 1@Level 2", "kind": "lift"}]
    _, rows = route_rows(data, cfg)
    assert rows["201@Level 2"]["links"][0].startswith("lift E1")


def test_extra_link_ramp_with_a_slope_is_checked(data, cfg):
    data["ramps"] = []
    cfg["extra_links"] = [{"from": "102@Level 1", "to": "201@Level 2", "kind": "ramp", "slope": 0.2}]
    _, rows = route_rows(data, cfg)
    assert rows["201@Level 2"]["status"] == "BLOCKED"


def test_bad_links_are_refused(data, cfg):
    with pytest.raises(ac.InputError):
        route_rows(data, cfg, links=["nonsense"])
    with pytest.raises(ac.InputError):
        route_rows(data, cfg, links=["999@Level 1=E1@Level 2"])
    with pytest.raises(ac.InputError):
        ac.run_checks(data, cfg, level="Level 1", user_links=["E1@Level 1=E1@Level 2"])  # Level 2 not read


def test_one_level_behavior_is_unchanged(data, cfg):
    result = ac.run_checks(data, cfg, level="Level 1", start_tokens=["101"])
    assert result["level"] == "Level 1" and result["rooms"] == 6 and result["doors"] == 5
    assert result["ramps"] == [] or all(r["low_level"] == "Level 1" for r in result["ramps"])
    assert all(r["level"] == "Level 1" for r in result["routes"])


def test_start_room_can_name_its_level(data, cfg):
    rooms = ac.rooms_on_level(data, ["Level 1", "Level 2"])
    with pytest.raises(ac.InputError):
        ac.resolve_starts(rooms, ["E1"])  # on both levels
    assert ac.resolve_starts(rooms, ["E1@Level 2"]) == ["11"]


def test_old_config_without_new_keys_still_loads(tmp_path):
    old = tmp_path / "old.json"
    old.write_text(json.dumps({"min_door_clear_width_in": 32, "door_width_deduction_in": 2,
                               "double_door_active_leaf_share": 0.5}), encoding="utf-8")
    loaded = ac.load_config(str(old))
    assert loaded["corridor_min_width_in"] == 44 and loaded["auto_link_lifts"] is False


def test_bad_new_config_values_are_refused(tmp_path):
    base = json.loads((SCRIPTS.parent / "config" / "default-thresholds.json").read_text(encoding="utf-8"))
    for key, value in (("ramp_max_slope", 0), ("corridor_name_regex", "("), ("pull_side_depth_in", "60")):
        bad = dict(base)
        bad[key] = value
        path = tmp_path / "bad.json"
        path.write_text(json.dumps(bad), encoding="utf-8")
        with pytest.raises(ac.InputError):
            ac.load_config(str(path))


def test_default_config_labels_the_new_values_as_examples():
    raw = (SCRIPTS.parent / "config" / "default-thresholds.json").read_text(encoding="utf-8")
    cfg = json.loads(raw)
    assert "EXAMPLE" in cfg["status"] and cfg["corridor_min_width_in"] == 44
    assert cfg["pull_side_depth_in"] == 60 and cfg["push_side_latch_extension_in"] == 12
    assert cfg["ramp_max_slope"] == 0.0833 and cfg["auto_link_lifts"] is False


def test_report_states_what_the_new_checks_do_not_see(data, cfg):
    text = ac.format_report(ac.run_checks(data, cfg, level=["Level 1", "Level 2"], start_tokens=["101"]), cfg)
    assert "Furniture, columns that are not in the boundary, and door swings" in text
    assert "does not see furniture, other door swings, or hardware" in text
    assert "Lifts / ramps" in text


# ---- command line ----------------------------------------------------------

def run_cli(*args):
    return subprocess.run([sys.executable, str(SCRIPTS / "accessibility_checks.py")] + list(args),
                          capture_output=True, text=True)


def test_command_line_takes_several_levels_and_a_link(tmp_path, data):
    data["ramps"] = []
    path = tmp_path / "read.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    out = run_cli(str(path), "--level", "Level 1", "--level", "Level 2", "--start", "101",
                  "--link", "E1@Level 1=E1@Level 2", "--json")
    assert out.returncode == 0, out.stderr
    result = json.loads(out.stdout)
    assert result["levels"] == ["Level 1", "Level 2"]
    rows = dict((r["number"] + "@" + r["level"], r) for r in result["routes"])
    assert rows["202@Level 2"]["status"] == "REACHABLE"


def test_command_line_bad_link_exits_2():
    out = run_cli(str(FIXTURES / "plan_geometry.json"), "--start", "101", "--link", "oops")
    assert out.returncode == 2 and "link" in out.stderr


# ---- ramps of linked models ------------------------------------------------

@pytest.fixture()
def link_data():
    return json.loads((FIXTURES / "plan_link_ramps.json").read_text(encoding="utf-8"))


def test_link_ramp_joins_host_rooms_and_shows_its_source(link_data, cfg):
    result, rows = route_rows(link_data, cfg)
    ramp = result["ramps"][0]
    assert ramp["source"] == "link" and ramp["link"] == "L1" and ramp["joined"] is True
    assert ramp["status"] == "PASS"
    row = rows["202@Level 2"]
    assert row["status"] == "REACHABLE" and row["doors"] == []
    assert row["links"][0].startswith("ramp Ramp B") and row["links"][0].endswith("link L1)")
    assert result["links"][0]["source"] == "model (link L1)"
    text = ac.format_report(result, cfg)
    assert "| Source |" in text and "link L1" in text


def test_host_ramp_shows_host_as_its_source(data, cfg):
    result, rows = route_rows(data, cfg)
    assert result["ramps"][0]["source"] == "host"
    assert rows["202@Level 2"]["links"][0].endswith("host)")


def test_link_ramp_with_unknown_slope_is_unknown_and_blocks_the_route(link_data, cfg):
    link_data["ramps"][0]["slope"] = None
    result, rows = route_rows(link_data, cfg)
    assert result["ramps"][0]["status"] == "UNKNOWN" and result["ramps"][0]["source"] == "link"
    assert rows["202@Level 2"]["status"] == "BLOCKED"
    assert rows["202@Level 2"]["links"][0].endswith("link L1)")
    cfg["unknown_slope_passes"] = True
    assert route_rows(link_data, cfg)[1]["202@Level 2"]["status"] == "REACHABLE"


def test_link_ramp_over_the_slope_limit_fails(link_data, cfg):
    link_data["ramps"][0]["slope"] = 0.1
    result, rows = route_rows(link_data, cfg)
    assert result["ramps"][0]["status"] == "FAIL"
    assert rows["202@Level 2"]["status"] == "BLOCKED"


def test_unloaded_links_are_reported_and_do_not_fail_the_checks(link_data, cfg):
    result, rows = route_rows(link_data, cfg)
    assert result["links_skipped"] == {"count": 1, "ids": [301]}
    text = ac.format_report(result, cfg)
    assert "not loaded were skipped (1)" in text and "301" in text


def test_read_without_a_skipped_entry_has_none(data, cfg):
    result, rows = route_rows(data, cfg)
    assert result["links_skipped"] is None
    assert "not loaded were skipped" not in ac.format_report(result, cfg)


def test_old_read_without_a_source_field_counts_as_host(data, cfg):
    assert "source" not in data["ramps"][0]
    assert ac.run_checks(data, cfg, level=["Level 1", "Level 2"])["ramps"][0]["source"] == "host"
