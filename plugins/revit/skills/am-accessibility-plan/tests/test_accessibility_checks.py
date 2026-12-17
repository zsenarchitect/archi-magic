"""Pure checks on a small synthetic read. No Revit needed."""
import json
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
    return json.loads((FIXTURES / "plan_basic.json").read_text(encoding="utf-8"))


@pytest.fixture()
def cfg():
    return ac.load_config()


def by_mark(rows):
    return dict((r["mark"], r) for r in rows)


def by_number(rows):
    return dict((r["number"], r) for r in rows)


def level_one(data):
    return ac.rooms_on_level(data, "Level 1"), ac.doors_on_level(data, "Level 1")


def test_default_config_is_labeled_as_example_values(cfg):
    assert "EXAMPLE" in cfg["status"]
    assert cfg["confirmed_by_user"] is False
    raw = (SCRIPTS.parent / "config" / "default-thresholds.json").read_text(encoding="utf-8")
    assert "not a code requirement" in raw


def test_door_clear_width_status(data, cfg):
    rows = by_mark(ac.door_widths(ac.doors_on_level(data, "Level 1"), cfg))
    assert rows["D1"]["status"] == "PASS" and rows["D1"]["clear_in"] == 34.0
    assert rows["D2"]["status"] == "PASS" and rows["D2"]["double"] is True  # 72 x 0.5 - 2 = 34
    assert rows["D4"]["status"] == "FAIL" and rows["D4"]["clear_in"] == 28.0
    assert rows["D5"]["status"] == "FAIL" and rows["D5"]["clear_in"] == 26.0  # one 28 in leaf
    assert rows["D6"]["status"] == "EXCLUDED"
    assert rows["D7"]["status"] == "UNKNOWN" and rows["D7"]["clear_in"] is None
    assert rows["D8"]["status"] == "FAIL" and rows["D8"]["clear_in"] == 30.5  # measured value wins


def test_threshold_comes_from_the_config(data, cfg):
    cfg["min_door_clear_width_in"] = 27
    rows = by_mark(ac.door_widths(ac.doors_on_level(data, "Level 1"), cfg))
    assert rows["D4"]["status"] == "PASS"
    assert rows["D5"]["status"] == "FAIL"


def test_unknown_width_can_pass_by_config(data, cfg):
    cfg["unknown_width_passes"] = True
    rows = by_mark(ac.door_widths(ac.doors_on_level(data, "Level 1"), cfg))
    assert rows["D7"]["status"] == "PASS"


def test_rooms_without_accessible_door(data, cfg):
    rooms, doors = level_one(data)
    rows = by_number(ac.rooms_without_accessible_door(rooms, doors, cfg))
    assert rows["104"]["reason"] == "ONLY_FAILING"
    assert rows["104"]["doors"] == [{"mark": "D4", "status": "FAIL"}]
    assert rows["105"]["reason"] == "ONLY_FAILING"  # D5 fails, D7 has no width
    assert rows["106"]["reason"] == "ONLY_FAILING"  # only D7, no width
    assert rows["107"]["reason"] == "ONLY_FAILING"
    assert rows["108"]["reason"] == "NO_DOOR"
    for ok in ("101", "102", "103"):
        assert ok not in rows


def test_target_filter_limits_the_rooms(data, cfg):
    rooms, doors = level_one(data)
    rows = ac.rooms_without_accessible_door(rooms, doors, cfg, targets="toilet")
    assert [r["number"] for r in rows] == ["104"]


def test_route_reaches_rooms_through_passing_doors(data, cfg):
    rooms, doors = level_one(data)
    rows = by_number(ac.routes(rooms, doors, cfg, ["101"]))
    assert rows["103"]["status"] == "REACHABLE"
    assert rows["103"]["path"] == ["101", "102", "103"]
    assert rows["103"]["doors"] == ["D2", "D3"]
    assert rows["102"]["hops"] == 1


def test_route_blocked_by_failing_doors(data, cfg):
    rooms, doors = level_one(data)
    rows = by_number(ac.routes(rooms, doors, cfg, ["101"]))
    assert rows["104"]["status"] == "BLOCKED" and rows["104"]["doors"] == ["D4"]
    assert rows["105"]["status"] == "BLOCKED" and rows["105"]["doors"] == ["D5"]
    assert rows["106"]["status"] == "BLOCKED"  # behind D5 and D7
    assert rows["106"]["doors"] == ["D5", "D7"]


def test_route_with_no_door_chain(data, cfg):
    rooms, doors = level_one(data)
    rows = by_number(ac.routes(rooms, doors, cfg, ["101"]))
    assert rows["108"]["status"] == "NO_ROUTE"
    assert "101" not in rows  # the start room is not a target


def test_revolving_door_is_never_a_route(data, cfg):
    rooms, doors = level_one(data)
    doors = doors + [{"id": 20, "mark": "D20", "level": "Level 1", "family": "Revolving_Door",
                      "type": "x", "width_in": 84.0, "from_room": 101, "to_room": 107}]
    rows = by_number(ac.routes(rooms, doors, cfg, ["101"]))
    assert rows["107"]["doors"] == ["D8"]  # still only the failing swing door


def test_start_room_by_number_or_id_and_errors(data):
    rooms, _ = level_one(data)
    assert ac.resolve_starts(rooms, ["101"]) == ["101"]
    assert ac.resolve_starts(rooms, ["102"]) == ["102"]
    with pytest.raises(ac.InputError):
        ac.resolve_starts(rooms, ["999"])


def test_level_filter_ignores_other_levels(data, cfg):
    result = ac.run_checks(data, cfg, level="Level 1", start_tokens=["101"])
    assert result["rooms"] == 8 and result["doors"] == 8
    assert all(r["number"] != "201" for r in result["routes"])


def test_report_says_not_a_code_review_and_labels_example_values(data, cfg):
    result = ac.run_checks(data, cfg, level="Level 1", start_tokens=["101"])
    text = ac.format_report(result, cfg)
    assert "not a code review" in text.lower()
    assert "EXAMPLE VALUES" in text
    assert "| Door |" in text and "D5" in text
    cfg["confirmed_by_user"] = True
    cfg["code_basis"] = "Project code basis"
    assert "confirmed by the user" in ac.format_report(result, cfg)


def test_report_without_start_skips_routes(data, cfg):
    text = ac.format_report(ac.run_checks(data, cfg, level="Level 1"), cfg)
    assert "Skipped: no start room" in text


def test_bad_config_values_are_refused(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"min_door_clear_width_in": "32", "door_width_deduction_in": 2,
                               "double_door_active_leaf_share": 0.5}), encoding="utf-8")
    with pytest.raises(ac.InputError):
        ac.load_config(str(bad))


def run_cli(*args):
    return subprocess.run([sys.executable, str(SCRIPTS / "accessibility_checks.py")] + list(args),
                          capture_output=True, text=True)


def test_command_line_prints_a_table():
    out = run_cli(str(FIXTURES / "plan_basic.json"), "--level", "Level 1", "--start", "101")
    assert out.returncode == 0, out.stderr
    assert "Not a code review" in out.stdout
    assert "BLOCKED" in out.stdout


def test_command_line_accepts_the_run_envelope(tmp_path):
    envelope = tmp_path / "run.json"
    payload = (FIXTURES / "plan_basic.json").read_text(encoding="utf-8")
    envelope.write_text(json.dumps({"payload": payload}), encoding="utf-8")
    out = run_cli(str(envelope), "--level", "Level 1", "--json")
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout)["doors"] == 8


def test_command_line_bad_start_exits_2():
    out = run_cli(str(FIXTURES / "plan_basic.json"), "--level", "Level 1", "--start", "999")
    assert out.returncode == 2
    assert "999" in out.stderr


def test_clearance_scope_is_none_without_patterns(data, cfg):
    rows = ac.door_clearances(data["doors"], data["rooms"], cfg)
    assert cfg["clearance_include_room_regex"] is not None  # the example file holds example patterns
    cfg["clearance_include_room_regex"] = cfg["clearance_exclude_room_regex"] = None
    rows = ac.door_clearances(data["doors"], data["rooms"], cfg)
    assert all(r["scope"] is None for r in rows)


def test_clearance_scope_exclude_wins_and_include_needs_a_match(cfg):
    rooms = {"1": {"name": "Corridor"}, "2": {"name": "Toilet"}, "3": {"name": "Open Office"},
             "4": {"name": "Storage Room"}, "5": {"name": "Classroom"}, "6": {"name": "Lounge"}}
    cfg["clearance_include_room_regex"] = "toilet|classroom|stair"
    cfg["clearance_exclude_room_regex"] = "storage|office"

    def scope(a, b):
        return ac.clearance_scope({"from_room": a, "to_room": b}, rooms, cfg)
    assert scope(1, 2) == "in"      # toilet off a corridor
    assert scope(1, 3) == "out"     # office is excluded
    assert scope(5, 4) == "out"     # storage off a classroom: exclude wins
    assert scope(1, 6) == "out"     # no side matches the include pattern
    assert scope(None, 2) == "in"   # to the outside, with a toilet
    assert scope(None, None) == "in"  # no room names at all: kept, can be an entrance


def test_clearance_scope_patterns_must_be_valid_regex(tmp_path):
    bad = tmp_path / "t.json"
    bad.write_text(json.dumps(dict(ac.load_config(), clearance_include_room_regex="(")), encoding="utf-8")
    with pytest.raises(ac.InputError):
        ac.load_config(str(bad))
