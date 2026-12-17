"""Fixes found by the Revit 2026 live check of #141 (fakes, no Revit)."""
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace as NS

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def fake_db():
    modes = NS(RevealHiddenElements=1, TemporaryHideIsolate=2, TemporaryViewProperties=3)
    element = NS(Name=object())  # like IronPython's getset_descriptor: no GetValue
    parameter = NS(SYMBOL_NAME_PARAM=7)
    return NS(Element=element, BuiltInParameter=parameter, TemporaryViewMode=modes)


def load(monkeypatch, name, extra):
    db = fake_db()
    monkeypatch.setitem(sys.modules, "pyrevit.api", NS(DB=db))
    for module, attrs in extra.items():
        monkeypatch.setitem(sys.modules, module, NS(**attrs))
    return runpy.run_path(str(SCRIPTS / name)), db


def test_name_of_falls_back_when_name_getvalue_is_missing(monkeypatch):
    stubs = {
        "duplicate_views": dict(bounded=None, can_edit=None, identifier=None, key=None, owner_state=None, viewports=None),
        "read_view_filter_graphics": dict(color=None, graphics=None, native_number=None, pattern_definition=None),
    }
    module, _ = load(monkeypatch, "read_color_legend.py", stubs)
    item = NS(get_parameter=None, Name="ignored",
              get_Parameter=lambda pid: NS(AsString=lambda: "Detail") if pid == 7 else None)
    assert module["name_of"](item) == "Detail"
    plain = NS(Name="Plain", get_Parameter=lambda pid: None)
    assert module["name_of"](plain) == "Plain"


def modes_view(enabled, active):
    manager = NS(IsModeAvailable=lambda mode: True, IsModeEnabled=lambda mode: enabled, IsModeActive=lambda mode: active)
    return NS(TemporaryViewModes=manager)


def test_require_normal_display_reads_active_not_enabled(monkeypatch):
    stubs = {
        "System.Collections.Generic": dict(HashSet=None, List=None),
        "System.Diagnostics": dict(Stopwatch=None),
        "System": dict(),
        "duplicate_views": dict(bounded=None, identifier=None, key=None),
        "read_color_parameter_values": dict(attachable_expression=None, signed_identifier=None),
        "read_view_filter_graphics": dict(filter_definition=None, graphics=None),
        "view_color_preview": dict(normalized_rule=None),
    }
    module, _ = load(monkeypatch, "color_filter_trial.py", stubs)
    check = module["require_normal_display"]
    check(modes_view(enabled=True, active=False))  # Revit: IsModeEnabled is True for every allowed mode
    with pytest.raises(ValueError):
        check(modes_view(enabled=True, active=True))


def derived_module(monkeypatch):
    stubs = {
        "duplicate_views": dict(bounded=None, can_edit=None, identifier=None, key=None, owner_state=None, viewports=None),
        "read_view_filter_graphics": dict(color=None, graphics=None, native_number=None, pattern_definition=None),
    }
    return load(monkeypatch, "read_color_legend.py", stubs)[0]


def other(item_id, kind):
    return {"id": item_id, "kind": "other", "native_kind": kind}


def test_mark_derived_marks_only_the_named_set(monkeypatch):
    module = derived_module(monkeypatch)
    rows = [other("1", "Element"), other("2", "Element"), other("3", "SketchPlane"),
            other("10", "DetailLine"), other("11", "LinearDimension"), other("12", "Sketch"),
            other("20", "DetailLine"),
            {"id": "30", "kind": "region", "native_kind": "FilledRegion"}]
    module["mark_derived"](rows, {"10", "11", "12"})
    marked = {row["id"]: row.get("derived") for row in rows}
    assert marked == {"1": "view_base", "2": "view_base", "3": "view_base", "10": "region_dependent",
                      "11": "region_dependent", "12": "region_dependent", "20": None, "30": None}


def test_mark_derived_refuses_too_many_base_elements(monkeypatch):
    module = derived_module(monkeypatch)
    rows = [other(str(index), "Element") for index in range(4)]
    module["mark_derived"](rows, set())
    assert all("derived" not in row for row in rows)


def test_existing_legend_ignores_derived_elements_only(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    module = runpy.run_path(str(SCRIPTS / "view_color_preview.py"))
    match = module["existing_legend_matches"]
    base = {"id": "5", "uid": "u5", "owner_id": "9", "kind": "other", "derived": "view_base"}
    foreign = {"id": "6", "uid": "u6", "owner_id": "9", "kind": "other"}
    existing = {"id": "9", "uid": "u9", "scale": 1, "frame": {"origin": [0, 0, 0], "right": [1, 0, 0], "up": [0, 1, 0]},
                "contents": [base], "placements": []}
    assert match({"existing": existing, "resources": {"solid": {"id": "20"}}}, []) is not None  # 0 rows, only derived content
    existing["contents"] = [base, foreign]
    assert match({"existing": existing, "resources": {"solid": {"id": "20"}}}, []) is None  # foreign content still blocks


def test_note_box_may_reach_above_the_insertion_point_by_one_text_size(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    module = runpy.run_path(str(SCRIPTS / "view_color_preview.py"))
    fits = module["note_fits_row"]
    size = 0.0078125
    row = {"swatch_bounds_ft": [0, -0.0117, 0.039, 0.0], "label_origin_ft": [0.0547, 0.0]}
    live_box = [0.048, -0.0193, 0.084, 0.0067]  # box read from Revit 2026 for a 3/32 in note
    assert fits(live_box, row, size)
    assert not fits([0.048, -0.0193, 0.084, 0.0 + 1.5 * size], row, size)


def test_paragraph_text_drops_one_trailing_mark(monkeypatch):
    module = derived_module(monkeypatch)
    assert module["paragraph_text"]("Beta\r") == "Beta"
    assert module["paragraph_text"]("Beta") == "Beta"
    assert module["paragraph_text"]("A\r\r") == "A\r"


def test_snapshot_digest_is_the_same_for_two_prints_of_one_double(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    module = runpy.run_path(str(SCRIPTS / "view_duplicate_preview.py"))
    digest = module["snapshot_digest"]
    # CPython prints 0.01926509186351706, IronPython 2.7 prints 0.019265091863517061 for the same double.
    short = {"bounds": [0.01926509186351706, 1.0], "n": 3}
    long = {"bounds": [0.019265091863517061, 1.0], "n": 3}
    assert short["bounds"][0] == long["bounds"][0]
    assert digest({"bounds": [0.01926509186351706 + 1e-17], "n": 3}) == digest({"bounds": [0.01926509186351706], "n": 3})
    assert digest(short) != digest({"bounds": [0.02, 1.0], "n": 3})


def test_preview_rows_returns_a_list_not_a_generator(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    module = runpy.run_path(str(SCRIPTS / "view_filter_transfer_preview.py"))
    row = {"id": "1", "name": "F", "visible": True, "enabled": True, "graphics": {}}
    rows = module["preview_rows"]({"id": "9", "name": "V", "placements": []}, [], [row], set())
    assert isinstance(rows, list) and rows[0][1][4] == "Add"


def test_plan_dimension_scripts_use_no_python3_only_syntax():
    """IronPython 2.7 runs these in Revit: no nonlocal, no raise-from (live check of #146)."""
    import re
    for name in ("plan_dimension_preview.py", "read_plan_dimensions.py", "probe_plan_dimensions.py",
                 "apply_plan_dimensions.py"):
        text = (SCRIPTS / name).read_text(encoding="utf-8")
        assert not re.search(r"^\s*nonlocal\b", text, re.M), name
        assert not re.search(r"\braise\b.*\bfrom\b\s+\w+\s*$", text, re.M), name
        assert "fullmatch" not in text, name  # re.fullmatch does not exist in IronPython 2.7
        assert ".copy()" not in text, name  # list.copy does not exist in IronPython 2.7
        assert "isprintable" not in text, name
        assert "file=sys" not in text, name  # print(..., file=) is a SyntaxError in IronPython 2.7


def test_grid_reference_matches_its_read_back_form(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    module = runpy.run_path(str(SCRIPTS / "plan_dimension_preview.py"))
    sig = module["signature"]
    plain = sig(["uid-a", "uid-b"], [5.0], [0, 0], [1, 0], 5.0, "16")
    read_back = sig(["uid-a:0:SURFACE", "uid-b:0:SURFACE"], [5.0], [0, 0], [1, 0], 5.0, "16")
    assert plain == read_back
    face = sig(["uid-a:3:SURFACE", "uid-b"], [5.0], [0, 0], [1, 0], 5.0, "16")
    assert face != plain  # other faces and shapes are not touched
    assert module["canonical_ref"]("a:b:0:SURFACE") == "a:b:0:SURFACE"
