import copy
import json
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import duplicate_views_preview as dvp  # noqa: E402

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "level_views_read.json"


@pytest.fixture
def raw():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


@pytest.fixture
def read(raw):
    return dvp.load_read(raw)


def names(preview):
    return [s["name"] for s in preview["steps"]]


def test_name_rule_default_and_custom():
    assert dvp.name_for(dvp.DEFAULT_RULE, "Floor Plan", "Level 2") == "Floor Plan Level 2"
    assert dvp.name_for("<level> - <prefix>", "Plan", "L1") == "L1 - Plan"
    assert dvp.name_for("<prefix>_<level>_<level>", "P", "L") == "P_L_L"
    assert dvp.name_for("  <prefix> <level> ", "P", "L") == "P L"


@pytest.mark.parametrize("rule", ["<prefix> <name>", "<prefix> <", "", "   "])
def test_name_rule_rejects_unknown_fields_and_empty(rule):
    with pytest.raises(ValueError):
        dvp.name_for(rule, "P", "L")


def test_level_list_comes_from_fixture_in_elevation_order(read):
    levels, problems = dvp.level_list(read, "all", [])
    assert problems == []
    assert [lv["name"] for lv in levels] == ["Level 1", "Level 2", "Level 3", "Roof"]


def test_all_levels_preview_marks_existing_name_as_blocked(read):
    # The fixture has a view "Plan Level 2", so prefix "Plan" collides on Level 2 only.
    preview = dvp.plan(read, "Source Plan", "all", "Plan")
    assert names(preview) == ["Plan Level 1", "Plan Level 2", "Plan Level 3", "Plan Roof"]
    assert [r[-1] for r in preview["after"]] == ["New", "BLOCKED: a view named \"Plan Level 2\" exists (ID 42)", "New", "New"]
    assert len(preview["blocked"]) == 1
    assert "Level \"Level 2\"" in preview["blocked"][0]


def test_clean_plan_uses_source_type_and_template(read):
    preview = dvp.plan(read, "Source Plan", "all", "Floor Plan")
    assert preview["blocked"] == []
    assert names(preview) == ["Floor Plan Level 1", "Floor Plan Level 2", "Floor Plan Level 3", "Floor Plan Roof"]
    assert {s["type_id"] for s in preview["steps"]} == {21}
    assert {s["template_id"] for s in preview["steps"]} == {31}
    assert preview["after"][0][:3] == [11, "Level 1", 0.0]
    assert preview["after"][0][4:6] == ["Floor Plan", "Template A"]
    assert preview["source_view"] == {"id": 41, "name": "Source Plan"}


def test_chosen_levels_by_name_and_id_and_exclude(read):
    preview = dvp.plan(read, "41", ["Level 3", "11"], "FP")
    assert names(preview) == ["FP Level 1", "FP Level 3"]
    preview = dvp.plan(read, "Source Plan", "all", "FP", exclude=["roof", "Level 2"])
    assert names(preview) == ["FP Level 1", "FP Level 3"]


def test_unknown_level_blocks(read):
    preview = dvp.plan(read, "Source Plan", ["Level 9"], "FP")
    assert any("Level \"Level 9\" was not found" in b for b in preview["blocked"])


def test_no_level_selected_blocks(read):
    preview = dvp.plan(read, "Source Plan", ["Level 1"], "FP", exclude=["Level 1"])
    assert preview["blocked"] == ["No level is selected."]


def test_collision_is_case_insensitive(raw):
    raw["views"].append({"id": 50, "name": "FLOOR PLAN LEVEL 1", "kind": "other", "view_type": "Legend"})
    preview = dvp.plan(dvp.load_read(raw), "Source Plan", ["Level 1", "Level 3"], "Floor Plan")
    assert "BLOCKED" in preview["after"][0][-1] and preview["after"][1][-1] == "New"


def test_name_of_a_view_template_blocks(raw):
    assert dvp.plan(dvp.load_read(raw), "Source Plan", ["Level 1"], "Plan", rule="<prefix> Review")["blocked"][0].count("view template") == 1
    raw["templates"][2]["name"] = "Plan Level 1"
    blocked = dvp.plan(dvp.load_read(raw), "Source Plan", ["Level 1"], "Plan")
    assert any("view template named \"Plan Level 1\"" in b for b in blocked["blocked"])


def test_same_name_for_two_new_views_blocks_both(read):
    preview = dvp.plan(read, "Source Plan", ["Level 1", "Level 3"], "Plan", rule="<prefix>")
    assert [r[-1] for r in preview["after"]] == ["BLOCKED: 2 new views would have this name"] * 2
    assert len(preview["blocked"]) == 2


def test_forbidden_character_and_empty_name_block(raw):
    raw["levels"].append({"id": 15, "name": "Roof: Top", "elevation": 48.0})
    preview = dvp.plan(dvp.load_read(raw), "Source Plan", ["Roof: Top"], "Plan")
    assert any("character Revit refuses (:)" in b for b in preview["blocked"])
    assert dvp.bad_name("") == "the name is empty"
    assert dvp.bad_name("A{B}") is not None and dvp.bad_name("A B") is None
    empty = dvp.plan(dvp.load_read(raw), "Source Plan", ["Level 1"], "  ", rule="<prefix>")
    assert any("prefix is empty" in b for b in empty["blocked"])


def test_two_levels_with_one_name_block_the_all_levels_list(raw):
    raw["levels"].append({"id": 16, "name": "level 1", "elevation": 60.0})
    preview = dvp.plan(dvp.load_read(raw), "Source Plan", "all", "FP")
    assert any("2 levels named" in b and "11, 16" in b for b in preview["blocked"])


def test_template_for_another_plan_kind_blocks(read):
    preview = dvp.plan(read, "Source Plan", ["Level 1"], "FP", template="Ceiling Template")
    assert any("is for CeilingPlan" in b for b in preview["blocked"])


def test_other_template_is_used_when_named(read):
    preview = dvp.plan(read, "Source Plan", ["Level 1"], "FP", template="33")
    assert preview["blocked"] == [] and preview["steps"][0]["template_id"] == 33


def test_source_without_template_needs_one(read):
    preview = dvp.plan(read, "Bare Plan", ["Level 1"], "FP")
    assert any("has no view template" in b for b in preview["blocked"])
    assert dvp.plan(read, "Bare Plan", ["Level 1"], "FP", template="Template A")["blocked"] == []


def test_source_must_be_a_plan_view(read):
    assert any("not found" in b for b in dvp.plan(read, "Section 1", ["Level 1"], "FP")["blocked"])
    assert any("not found" in b for b in dvp.plan(read, "999", ["Level 1"], "FP")["blocked"])


def test_existing_plan_on_a_level_is_a_warning_not_a_block(read):
    preview = dvp.plan(read, "Source Plan", ["Level 2"], "FP")
    assert preview["blocked"] == []
    assert any("Level \"Level 2\" already has 1 plan view" in w for w in preview["warnings"])


def test_escaped_text_is_decoded(raw):
    raw["escaped"] = True
    raw["levels"][1]["name"] = "Niveau \\u00e9"
    preview = dvp.plan(dvp.load_read(raw), "Source Plan", ["Niveau é"], "Plan")
    assert names(preview) == ["Plan Niveau é"]


def test_run_envelope_with_string_result_is_accepted(raw):
    envelope = {"status": "ok", "result": json.dumps(raw)}
    assert len(dvp.load_read(envelope)["levels"]) == 4
    with pytest.raises(ValueError):
        dvp.load_read({"foo": 1})


def test_cli_exit_codes_and_output_file(tmp_path, capsys):
    out = tmp_path / "plan.json"
    base = ["--read", str(FIXTURE), "--source", "Source Plan", "--out", str(out)]
    assert dvp.main(base + ["--all-levels", "--prefix", "Floor Plan"]) == 0
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["kind"] == "change-preview" and len(saved["steps"]) == 4
    assert "Creates 4 views." in capsys.readouterr().out
    assert dvp.main(base + ["--all-levels", "--prefix", "Plan"]) == 1
    assert "BLOCKED" in capsys.readouterr().out
    assert dvp.main(base + ["--prefix", "Plan"]) == 2
    assert dvp.main(base + ["--level", "Level 1", "--all-levels", "--prefix", "Plan"]) == 2
    assert dvp.main(["--read", str(tmp_path / "nope.json"), "--source", "x", "--all-levels",
                     "--prefix", "P", "--out", str(out)]) == 2


def test_plan_does_not_change_the_read(raw):
    before = copy.deepcopy(raw)
    dvp.plan(dvp.load_read(raw), "Source Plan", "all", "Plan")
    assert raw == before
