# -*- coding: utf-8 -*-
"""Tests for scripts/names_preview.py (bulk names recipe). No Revit needed."""
import ast
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
sys.path.insert(0, os.path.join(SCRIPTS, "lib"))
sys.path.insert(0, SCRIPTS)

import names_preview as np  # noqa: E402


def item(i, name, number=None, view_type="Detail", status="NotOwned", owner=None):
    return {"id": i, "name": name, "number": number, "view_type": view_type, "owner": owner, "status": status}


def views_read(items=None, context=None):
    return {"kind": "views", "count": 3, "workshared": True,
            "items": items or [item(1, "Alpha"), item(2, "Beta"), item(3, "Gamma")],
            "context_names": context or []}


def sheets_read():
    return {"kind": "sheets", "count": 2, "workshared": False,
            "items": [item(10, "Floor Plan", "A101", "Sheet"), item(11, "Sections", "A201", "Sheet")],
            "context_names": []}


def apply_steps(read, preview):
    """Replay the steps and fail when any step makes a duplicate view name."""
    names = dict((i["id"], i["name"]) for i in read["items"])
    others = [c["name"].lower() for c in read.get("context_names", [])]
    for eid, old, new in preview["steps"]:
        assert names[eid] == old
        names[eid] = new
        if read["kind"] == "views":
            all_names = [n.lower() for n in names.values()] + others
            assert len(all_names) == len(set(all_names)), "duplicate after step %s" % eid
    return names


def test_parse_table_with_header_quotes_and_tabs():
    rows = np.parse_table('id,new_name\n1,"Detail, north"\n2,Plain\n')
    assert rows == [(1, "Detail, north"), (2, "Plain")]
    assert np.parse_table("5\tFive\n6\tSix") == [(5, "Five"), (6, "Six")]
    with pytest.raises(ValueError):
        np.parse_table("1,a,b")
    with pytest.raises(ValueError):
        np.parse_table("id,new_name")


def test_rename_counts_unchanged_and_changed():
    read = views_read()
    p = np.compute(read, [(1, "One"), (2, "Beta")])
    assert p["counts"]["changed"] == 1 and p["counts"]["unchanged"] == 1
    assert p["before"] == [["1", "Detail", "Alpha"]] and p["after"] == [["1", "Detail", "One"]]
    assert p["steps"] == [[1, "Alpha", "One"]]
    assert p["ownership_ids"] == [1]
    assert not p["blocked"]


def test_duplicate_new_names_block():
    p = np.compute(views_read(), [(1, "Same"), (2, "same")])
    assert p["blocked"] and p["steps"] == []
    assert any("also used" in w["text"] for w in p["warnings"])


def test_name_used_by_unchanged_or_outside_view_blocks():
    p = np.compute(views_read(), [(1, "Beta")])
    assert p["blocked"]
    p = np.compute(views_read(context=[{"id": 99, "name": "Taken"}]), [(1, "TAKEN")])
    assert p["blocked"]


def test_forbidden_characters_and_empty_names_block():
    for bad in ["A:B", "A{1}", "A[1]", "A|B", "A;B", "A<B", "A?B", "A`B", "A~B", "A\\B", "A\nB"]:
        p = np.compute(views_read(), [(1, bad)])
        assert p["blocked"], bad
    assert np.compute(views_read(), [(1, "")])["blocked"]
    assert np.compute(views_read(), [(1, "   ")])["blocked"]


def test_unknown_and_repeated_ids_block():
    assert np.compute(views_read(), [(99, "X")])["blocked"]
    assert np.compute(views_read(), [(1, "X"), (1, "Y")])["blocked"]


def test_swap_uses_a_temporary_name():
    read = views_read()
    p = np.compute(read, [(1, "Beta"), (2, "Alpha")])
    assert not p["blocked"]
    assert p["counts"]["temporary"] == 1
    assert len(p["steps"]) == 3
    assert any(s[2].startswith("__tmp_") for s in p["steps"])
    final = apply_steps(read, p)
    assert final == {1: "Beta", 2: "Alpha", 3: "Gamma"}


def test_ring_of_three_and_chain_are_ordered():
    read = views_read()
    p = np.compute(read, [(1, "Beta"), (2, "Gamma"), (3, "Alpha")])
    assert not p["blocked"]
    assert apply_steps(read, p) == {1: "Beta", 2: "Gamma", 3: "Alpha"}
    chain = np.compute(read, [(1, "Beta"), (2, "Delta")])  # 2 must move first, no temp name
    assert chain["counts"]["temporary"] == 0
    assert chain["steps"][0][0] == 2
    assert apply_steps(read, chain) == {1: "Beta", 2: "Delta", 3: "Gamma"}


def test_case_only_change_of_own_name_is_allowed():
    read = views_read()
    p = np.compute(read, [(1, "ALPHA")])
    assert not p["blocked"] and p["counts"]["changed"] == 1


def test_sheet_duplicate_names_only_warn():
    p = np.compute(sheets_read(), [(10, "Sections")])
    assert not p["blocked"]
    assert p["warnings"] and not p["warnings"][0]["blocking"]
    assert p["columns"][1] == "Number" and p["before"][0][1] == "A101"
    assert any("sheet-renumber" in n for n in p["notes"])


def test_owned_by_other_user_blocks_or_is_left_out():
    read = views_read([item(1, "Alpha", status="OwnedByOtherUser", owner="someone"), item(2, "Beta")])
    p = np.compute(read, [(1, "One"), (2, "Two")])
    assert p["blocked"]
    p = np.compute(read, [(1, "One"), (2, "Two")], skip_owned=True)
    assert not p["blocked"] and p["counts"]["skipped"] == 1 and p["ownership_ids"] == [2]


def test_pattern_expansion_and_missing_field():
    read = views_read()
    fields = {"1": {"place": "Level 1"}, "2": {"place": "Level 2"}}
    rows, errors = np.expand_pattern("FIXED @ {place}", read["items"], fields)
    assert rows[0] == (1, "FIXED @ Level 1") and rows[1] == (2, "FIXED @ Level 2")
    assert errors == [(3, "Field {place} has no value.")]
    p = np.compute(read, rows, pattern_errors=errors)
    assert p["blocked"]
    rows, errors = np.expand_pattern("{name} ({number})", sheets_read()["items"], {})
    assert rows[0] == (10, "Floor Plan (A101)") and not errors


def test_no_change_plan_is_blocked():
    p = np.compute(views_read(), [(1, "Alpha")])
    assert p["blocked"] and p["counts"]["unchanged"] == 1


def test_escaped_read_is_restored():
    read = {"kind": "sheets", "escaped": True, "items": [dict(item(1, "Caf\\u00e9", "A1", "Sheet"))],
            "context_names": []}
    loaded = np.load_read(read)
    assert loaded["items"][0]["name"] == u"Café"


def test_compare_apply_result_and_fresh_read():
    read = views_read()
    p = np.compute(read, [(1, "One")])
    assert np.compare(p, np.actual_names({"result": {"rows": [[1, "One"]], "escaped": False}})) == []
    assert np.compare(p, {1: "Other"})
    fresh = {"kind": "views", "items": [item(1, "One")], "context_names": []}
    assert np.compare(p, np.actual_names(fresh)) == []


def test_cli_compute_and_compare(tmp_path, capsys):
    read = tmp_path / "read.json"
    table = tmp_path / "t.csv"
    out = tmp_path / "p.json"
    read.write_text(json.dumps(views_read()))
    table.write_text("id,new_name\n1,One\n2,Two\n")
    assert np.main(["compute", "--read", str(read), "--table", str(table), "--out", str(out)]) == 0
    preview = json.loads(out.read_text(encoding="utf-8"))
    assert preview["counts"]["changed"] == 2
    run = tmp_path / "run.json"
    run.write_text(json.dumps({"result": {"rows": [[1, "One"], [2, "Two"]], "escaped": False}}))
    assert np.main(["compare", "--preview", str(out), "--actual", str(run)]) == 0
    run.write_text(json.dumps({"result": {"rows": [[1, "One"], [2, "Nope"]], "escaped": False}}))
    assert np.main(["compare", "--preview", str(out), "--actual", str(run)]) == 1
    table.write_text("id,new_name\n1,A:B\n")
    assert np.main(["compute", "--read", str(read), "--table", str(table), "--out", str(out)]) == 1
    assert "BLOCKED" in capsys.readouterr().out


@pytest.mark.parametrize("name", ["read_names.py", "apply_names.py"])
def test_revit_scripts_have_no_f_strings(name):
    with open(os.path.join(SCRIPTS, name), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    assert not [n for n in ast.walk(tree) if isinstance(n, ast.JoinedStr)]
