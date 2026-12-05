import copy
import hashlib
import json
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import delete_approval  # noqa: E402
import purge_preview as pp  # noqa: E402

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "purge_type_usage.json"


@pytest.fixture
def raw():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


@pytest.fixture
def read(raw):
    return pp.load_read(raw)


def test_types_come_before_materials_even_when_named_last(read):
    # Floor B and Floor D are unplaced and use Material B only.
    preview = pp.plan(read, ["Floor B", "Floor D"], ["Material B"])
    assert preview["blocked"] == []
    assert [s["kind"] for s in preview["steps"]] == ["type", "type", "material"]
    assert [s["order"] for s in preview["steps"]] == [1, 2, 3]
    assert [d["name"] for d in preview["deletions"]] == ["Floor B", "Floor D", "Material B"]


def test_material_first_in_request_is_still_after_types(read):
    preview = pp.plan(read, ["Floor A"], ["Material E"])
    assert [s["name"] for s in preview["steps"]] == ["Floor A", "Material E"]
    assert preview["blocked"] == []


def test_type_with_placed_instances_blocks(read):
    preview = pp.plan(read, ["Floor C"], [])
    assert any("4 placed instances" in b for b in preview["blocked"])
    assert preview["after"][0][-1].startswith("BLOCKED")


def test_one_placed_instance_uses_singular(raw):
    raw["types"][0]["placed"] = 1
    preview = pp.plan(pp.load_read(raw), ["Floor A"], [])
    assert any("1 placed instance use" in b for b in preview["blocked"])


def test_material_used_by_type_outside_plan_blocks_and_names_the_type(read):
    # Material B is also used by the unplaced Floor D, which is not in the plan.
    preview = pp.plan(read, ["Floor B"], ["Material B"])
    assert len(preview["blocked"]) == 1
    assert "Floor D" in preview["blocked"][0] and "Add the unplaced type" in preview["blocked"][0]
    assert preview["after"][-1][-1].startswith("BLOCKED: used by 1 type")


def test_material_used_by_family_type_blocks(read):
    preview = pp.plan(read, ["Floor E"], ["Material D"])
    messages = " ".join(preview["blocked"])
    assert "Stool" in messages and "placed unknown" in messages
    assert any("2 placed instances" in b for b in preview["blocked"])


def test_material_used_by_other_category_blocks(read):
    preview = pp.plan(read, [], ["Material F"])
    assert any("Wall A" in b for b in preview["blocked"])


def test_material_with_no_user_outside_plan_is_allowed(read):
    preview = pp.plan(read, ["Floor A"], ["Material E"])
    assert preview["blocked"] == []
    assert preview["warnings"]  # the not-read note is always there


def test_unknown_and_ambiguous_names_block(raw):
    raw["types"].append(dict(raw["types"][0], id=190))
    read = pp.load_read(raw)
    assert any("not found" in b for b in pp.plan(read, ["No such type"], [])["blocked"])
    assert any("matches 2 items (IDs 101, 190)" in b for b in pp.plan(read, ["floor a"], [])["blocked"])
    assert pp.plan(read, ["190"], [])["blocked"] == []


def test_name_match_is_case_insensitive_and_ids_work(read):
    preview = pp.plan(read, ["floor b", "104"], [])
    assert [s["id"] for s in preview["steps"]] == [102, 104]


def test_repeated_name_is_planned_once(read):
    preview = pp.plan(read, ["Floor B", "102"], [])
    assert len(preview["steps"]) == 1


def test_empty_request_blocks(read):
    assert pp.plan(read, [], [])["blocked"] == ["Nothing to delete. Name at least one type or material."]


def test_deleting_every_type_of_a_category_blocks(raw):
    raw["types"] = [t for t in raw["types"] if t["id"] in (102, 104)]
    preview = pp.plan(pp.load_read(raw), ["Floor B", "Floor D"], [])
    assert any("every Floors type" in b for b in preview["blocked"])


def test_incomplete_family_scan_is_a_warning_for_materials(raw):
    raw["families_complete"] = False
    preview = pp.plan(pp.load_read(raw), ["Floor A"], ["Material E"])
    assert preview["blocked"] == []
    assert any("family type scan stopped" in w for w in preview["warnings"])


def test_escaped_text_is_decoded():
    raw = {"escaped": True, "document": "P", "families_complete": True,
           "types": [{"id": 1, "name": "Dalle b\\u00e9ton", "category": "Floors", "placed": 0, "material_ids": []},
                     {"id": 2, "name": "Other", "category": "Floors", "placed": 0, "material_ids": []}],
           "materials": []}
    preview = pp.plan(pp.load_read(raw), ["Dalle béton"], [])
    assert preview["deletions"][0]["name"] == "Dalle béton"


def test_run_envelope_with_string_result_is_accepted(raw):
    envelope = {"status": "ok", "result": json.dumps(raw)}
    assert len(pp.load_read(envelope)["types"]) == 5
    with pytest.raises(ValueError):
        pp.load_read({"foo": 1})


def test_preview_passes_the_delete_approval_rules(read):
    preview = pp.plan(read, ["Floor B", "Floor D"], ["Material B"])
    rows = delete_approval.planned_deletions(preview)
    assert list(rows) == ["102", "104", "202"]
    text = delete_approval.delete_list(rows)
    assert text.startswith("Delete: 3 elements") and "Material B" in text


def test_cli_writes_preview_and_sets_exit_codes(tmp_path, capsys):
    out = tmp_path / "p.json"
    base = ["--read", str(FIXTURE), "--out", str(out)]
    assert pp.main(base + ["--type", "Floor B", "--type", "Floor D", "--material", "Material B"]) == 0
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["kind"] == "change-preview" and len(saved["deletions"]) == 3
    assert "Deletes 3 elements" in capsys.readouterr().out
    assert pp.main(base + ["--type", "Floor C"]) == 1
    assert "Plan is blocked" in capsys.readouterr().out
    assert pp.main(["--read", str(tmp_path / "missing.json"), "--out", str(out), "--type", "x"]) == 2
    assert hashlib.sha256(out.read_bytes()).hexdigest()  # file still readable after a failed run


def test_load_does_not_mutate_input(raw):
    before = copy.deepcopy(raw)
    pp.plan(pp.load_read(raw), ["Floor A"], ["Material E"])
    assert raw == before
