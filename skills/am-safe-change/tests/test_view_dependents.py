# -*- coding: utf-8 -*-
"""Tests for scripts/lib/view_dependents.py and scripts/view_dependents_plan.py. No Revit needed."""
import ast
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
sys.path.insert(0, os.path.join(SCRIPTS, "lib"))
sys.path.insert(0, SCRIPTS)

import detail_marker_logic as dm  # noqa: E402
import view_dependents as vd  # noqa: E402
import view_dependents_plan as cli  # noqa: E402

SHEET = 100
PLAN_1, PLAN_2, SECTION_A = 10, 20, 30
DUP = 400       # the detail to delete
KEEP = 300      # an equal detail, with a viewport on a sheet
UNPLACED = 500  # an equal detail with no viewport
M1, M2, CALLOUT = 7001, 7002, 7003


def placed(viewport_id, number):
    return {"sheet_id": SHEET, "sheet_number": "A-401", "viewport_id": viewport_id, "detail_number": number}


def view(i, name, kind, sheet=None, hidden=None):
    return {"id": i, "name": name, "view_type": kind, "title_on_sheet": None, "sheet": sheet,
            "hidden_viewport_ids": hidden or []}


def read_fixture(markers_in_two_views=True, with_callout=False):
    refs = [{"id": M1, "kind": "section", "name": "n", "host_view_id": PLAN_1, "target_view_id": DUP}]
    deps = [{"id": DUP, "category": "Views", "class": "ViewSection", "name": "Detail 24", "owner_view_id": None},
            {"id": 4101, "category": "Viewports", "class": "Viewport", "name": "No Title", "owner_view_id": None},
            {"id": M1, "category": "Views", "class": "Element", "name": "n", "owner_view_id": PLAN_1}]
    if markers_in_two_views:
        refs.append({"id": M2, "kind": "section", "name": "n", "host_view_id": PLAN_2, "target_view_id": DUP})
        deps.append({"id": M2, "category": "Views", "class": "Element", "name": "n", "owner_view_id": PLAN_2})
    if with_callout:
        refs.append({"id": CALLOUT, "kind": "callout", "name": "n", "host_view_id": SECTION_A,
                     "target_view_id": DUP})
        deps.append({"id": CALLOUT, "category": "Callouts", "class": "Element", "name": "n",
                     "owner_view_id": SECTION_A})
    return {"document": "Test",
            "views": [view(PLAN_1, "Level 1 plan", "FloorPlan"), view(PLAN_2, "Level 2 plan", "FloorPlan"),
                      view(SECTION_A, "Section A", "Section", placed(900, "1")),
                      view(KEEP, "Detail 12", "Detail", placed(3100, "12"), [3101]),
                      view(DUP, "Detail 24", "Detail", placed(4100, "24"), [4101]),
                      view(UNPLACED, "Detail 99", "Detail")],
            "references": refs, "dependents": {str(DUP): deps}}


def test_summary_lists_markers_viewports_callouts_and_others():
    summary = vd.summarize_dependents(read_fixture(with_callout=True), DUP)
    assert summary["state"] == "placed"
    assert [m["id"] for m in summary["markers"]] == [M1, M2]
    assert [m["id"] for m in summary["callouts"]] == [CALLOUT]
    assert summary["markers"][1]["host_name"] == "Level 2 plan"
    assert [(v["id"], v["placed"]) for v in summary["viewports"]] == [(4100, True), (4101, False)]
    assert summary["other"] == []
    text = vd.summary_text(summary, [])
    assert "Marker 7001 in Level 1 plan" in text and "Callout 7003" in text and "Hidden viewport 4101" in text


def test_summary_of_a_view_with_its_viewport_removed():
    read = read_fixture()
    for v in read["views"]:
        if v["id"] == DUP:
            v["sheet"] = None
    summary = vd.summarize_dependents(read, DUP)
    assert summary["state"] == "viewport removed"
    assert [v["placed"] for v in summary["viewports"]] == [False]


def test_propose_offers_only_placed_candidates():
    result = vd.propose(read_fixture(), DUP)
    assert [c["view_id"] for c in result["candidates"]] == [SECTION_A, KEEP]
    assert all(c["options"] == ["retarget", "delete_marker"] for c in result["choices"])
    read = read_fixture()
    for v in read["views"]:
        if v["id"] in (KEEP, SECTION_A):
            v["sheet"] = None
    assert all(c["options"] == ["delete_marker"] for c in vd.propose(read, DUP)["choices"])


def test_retarget_marker_then_delete_one_marker():
    read = read_fixture(markers_in_two_views=False)
    preview = vd.plan_retarget_delete(read, DUP, KEEP)
    assert not preview["blocked"]
    assert [s["action"] for s in preview["steps"]] == ["retarget", "delete_view"]
    assert preview["steps"][0]["to_view_id"] == KEEP
    assert str(M1) not in [d["id"] for d in preview["deletions"]]
    assert str(DUP) in [d["id"] for d in preview["deletions"]]


def test_marker_used_by_two_views_is_retargeted_in_both():
    preview = vd.plan_retarget_delete(read_fixture(), DUP, KEEP)
    assert not preview["blocked"]
    assert [s["marker_id"] for s in preview["steps"] if s["action"] == "retarget"] == [M1, M2]
    assert [s["action"] for s in preview["steps"]][-1] == "delete_view"
    assert preview["steps"][-1]["expected_deleted_ids"] == sorted([DUP, 4101])


def test_delete_marker_too_keeps_the_marker_in_the_delete_list():
    preview = vd.plan_retarget_delete(read_fixture(), DUP, KEEP, delete_markers=[M2])
    assert not preview["blocked"]
    assert [s["marker_id"] for s in preview["steps"] if s["action"] == "retarget"] == [M1]
    assert str(M2) in [d["id"] for d in preview["deletions"]]
    only_delete = vd.plan_retarget_delete(read_fixture(), DUP, None, delete_markers=[M1, M2])
    assert not only_delete["blocked"]
    assert [s["action"] for s in only_delete["steps"]] == ["delete_view"]


def test_blocks_when_target_has_no_viewport_on_a_sheet():
    preview = vd.plan_retarget_delete(read_fixture(), DUP, UNPLACED)
    assert preview["blocked"]
    assert any(w["blocking"] and "no viewport on a sheet" in w["text"] for w in preview["warnings"])


def test_blocks_without_a_target_for_a_marker():
    preview = vd.plan_retarget_delete(read_fixture(), DUP, None)
    assert preview["blocked"]
    assert any("need a target view" in w["text"] for w in preview["warnings"])


def test_blocks_target_that_is_the_view_or_missing():
    assert vd.plan_retarget_delete(read_fixture(), DUP, DUP)["blocked"]
    assert vd.plan_retarget_delete(read_fixture(), DUP, 9999)["blocked"]


def test_blocks_when_the_read_has_no_dependents():
    read = read_fixture()
    del read["dependents"]
    assert vd.plan_retarget_delete(read, DUP, KEEP)["blocked"]


def test_callout_is_pointed_like_a_marker():
    preview = vd.plan_retarget_delete(read_fixture(with_callout=True), DUP, KEEP)
    assert not preview["blocked"]
    assert CALLOUT in [s.get("marker_id") for s in preview["steps"]]


def test_view_with_no_markers_needs_no_target():
    read = read_fixture(markers_in_two_views=False)
    read["references"] = []
    read["dependents"][str(DUP)] = [d for d in read["dependents"][str(DUP)] if d["id"] != M1]
    preview = vd.plan_retarget_delete(read, DUP, None)
    assert not preview["blocked"] and [s["action"] for s in preview["steps"]] == ["delete_view"]


def test_cli_list_and_plan(tmp_path, capsys):
    refs = tmp_path / "refs.json"
    out = tmp_path / "remove.json"
    refs.write_text(json.dumps({"status": "ok", "result": read_fixture()}))
    assert cli.main(["list", "--read", str(refs), "--view", str(DUP)]) == 0
    assert "Views with a viewport on a sheet" in capsys.readouterr().out
    assert cli.main(["plan", "--read", str(refs), "--view", str(DUP), "--target", str(KEEP),
                     "--out", str(out)]) == 0
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["kind"] == "change-preview" and not saved["blocked"]
    assert cli.main(["plan", "--read", str(refs), "--view", str(DUP), "--target", str(UNPLACED),
                     "--out", str(out)]) == 1
    assert cli.main(["plan", "--read", str(tmp_path / "missing.json"), "--view", "1", "--out", str(out)]) in (2,)


def test_scripts_have_no_f_strings():
    for path in (os.path.join(SCRIPTS, "lib", "view_dependents.py"), os.path.join(SCRIPTS, "view_dependents_plan.py")):
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        assert not [n for n in ast.walk(tree) if isinstance(n, ast.JoinedStr)]
