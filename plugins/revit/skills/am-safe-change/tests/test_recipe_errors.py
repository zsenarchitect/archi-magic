# -*- coding: utf-8 -*-
"""Tests for scripts/lib/recipe_errors.py and its three call sites.

The shared shape comes from ArchLang's compiler diagnostics
(ChanMeng666/archlang, src/diagnostics.ts and src/diagnostic-json.ts):
a stable code, a severity, a message, a place, and a fix the agent can
use without a docs lookup. The call sites are the detail-views compute
step, the material-colors request check, and the run "failures" list.

Run either way:
    python -m pytest plugins/revit/skills/am-safe-change/tests -q
    python plugins/revit/skills/am-safe-change/tests/test_recipe_errors.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts", "lib"))

import recipe_errors as rerr  # noqa: E402
import detail_views as dv  # noqa: E402
import material_colors as mc  # noqa: E402
import run_checks as checks  # noqa: E402


def mat(i, name="M%d" % 1, shading=None, pattern=None, used=None):
    return {"id": i, "name": name, "shading": shading,
            "surface_pattern_id": 7 if pattern is not None else None,
            "surface_pattern_name": "Diagonal" if pattern is not None else None,
            "surface_pattern_color": pattern,
            "used_by_categories": used or []}


BASE = [mat(1, "Floor - Timber", [210, 180, 140], [90, 90, 90], ["Floors"]),
        mat(2, "Wall - Paint", [240, 240, 240], None, ["Walls"])]


def mreq(items):
    return {"kind": "material-colors", "source": "am-safe-change", "items": items}


def read_fixture():
    """One sheet with the field report's viewports, plus two sections."""
    return {
        "document": "Test",
        "sheets": [{
            "id": 100, "number": "A401", "name": "Details",
            "viewports": [
                {"id": 1, "view_id": 11, "view_name": "Detail 10",
                 "detail_number": 10, "viewport_type_id": 900,
                 "label_offset": [0.01, 0.01], "label_line_length": 0.81,
                 "box_center": [1.0, 2.0, 0.0]},
                {"id": 2, "view_id": 12, "view_name": "Detail 11",
                 "detail_number": 11, "viewport_type_id": 900,
                 "label_offset": [0.01, 0.01], "label_line_length": 0.81,
                 "box_center": [3.0, 2.0, 0.0]},
            ],
        }],
        "sections": [
            {"id": 50, "name": "Floor transition A"},
            {"id": 51, "name": "Floor transition B"},
        ],
    }


def one_detail(**kw):
    d = {"name": "X", "x": 1.0, "y": 1.0, "source_view_id": 50,
         "source_view_name": "Floor transition A"}
    d.update(kw)
    return d


# --- the shared shape ------------------------------------------------------


def test_make_fills_fix_from_catalog():
    err = rerr.make("E_SHEET_MISSING", "Sheet 7 is not in the read result.", where=7)
    assert err["code"] == "E_SHEET_MISSING"
    assert err["severity"] == "error"
    assert err["where"] == 7
    assert err["fix"]  # the catalog fix, no docs lookup needed
    assert "hints" not in err


def test_make_explicit_fix_wins_over_catalog():
    err = rerr.make("E_SHEET_MISSING", "Sheet 7 is not in the read result.",
                    fix="Read sheet 7 again.", where=7)
    assert err["fix"] == "Read sheet 7 again."


def test_make_unknown_code_without_fix_has_no_fix():
    err = rerr.make("E_SOMETHING_NEW", "Something broke.")
    assert err["fix"] is None


def test_make_bad_severity_raises():
    try:
        rerr.make("E_SHEET_MISSING", "Sheet 7 is not in the read result.",
                  severity="fatal")
    except ValueError:
        return
    raise AssertionError("bad severity must fail")


def test_text_carries_code_message_and_fix():
    err = rerr.make("E_SHEET_MISSING", "Sheet 7 is not in the read result.", where=7)
    line = rerr.text(err)
    assert line.startswith("[E_SHEET_MISSING] Sheet 7 is not in the read result.")
    assert "Fix: " in line
    plain = rerr.make("E_SOMETHING_NEW", "Something broke.")
    assert rerr.text(plain) == "[E_SOMETHING_NEW] Something broke."


def test_to_warning_blocking_follows_severity():
    err = rerr.make("E_SHEET_MISSING", "Sheet 7 is not in the read result.", where=7)
    w = rerr.to_warning(err)
    assert w == {"row": "7", "text": rerr.text(err), "blocking": True}
    warn = rerr.make("E_DETAIL_NUMBER_NOT_INTEGER", "Detail number 'A' is not an integer.",
                     where=9, severity="warning")
    w2 = rerr.to_warning(warn, row="Detail A")
    assert w2["row"] == "Detail A"
    assert w2["blocking"] is False


def test_recipe_error_is_a_value_error_with_the_dict():
    try:
        rerr.fail("E_SHEET_MISSING", "Sheet 7 is not in the read result.", where=7)
    except rerr.RecipeError as e:
        assert isinstance(e, ValueError)
        assert e.error["code"] == "E_SHEET_MISSING"
        assert "[E_SHEET_MISSING]" in str(e)
        return
    raise AssertionError("fail must raise RecipeError")


def test_catalog_covers_every_code_the_call_sites_use():
    used = ["E_READ_MISSING", "E_SHEET_MISSING", "E_REFERENCE_MISSING",
            "E_REFERENCE_NO_LABEL", "E_REFERENCE_NO_TYPE", "E_SOURCE_MISSING",
            "E_COPY_METHOD_UNKNOWN", "E_DETAIL_NUMBER_USED",
            "E_DETAIL_NUMBER_NOT_INTEGER", "E_REQUEST_KIND", "E_REQUEST_EMPTY",
            "E_MATERIAL_NO_ID", "E_MATERIAL_DUPLICATE", "E_MATERIAL_NOT_FOUND",
            "E_MATERIAL_BAD_RGB", "E_MATERIAL_NO_CHANGE", "E_REVIT_FAILURE"]
    for code in used:
        entry = rerr.CATALOG.get(code)
        assert entry is not None, code
        assert entry["cause"] and entry["fix"], code


# --- call site 1: detail-views compute ------------------------------------


def test_detail_plan_clean_has_empty_errors():
    p = dv.compute_detail_plan(read_fixture(), 100, 1, [one_detail()])
    assert not p["blocked"]
    assert p["errors"] == []
    assert p["warnings"] == []


def test_detail_plan_missing_sheet_has_code_and_fix():
    p = dv.compute_detail_plan(read_fixture(), 999, 1, [one_detail()])
    assert p["blocked"]
    assert [e["code"] for e in p["errors"]] == ["E_SHEET_MISSING"]
    assert p["errors"][0]["where"] == 999
    assert p["errors"][0]["fix"]
    assert p["warnings"][0]["text"].startswith("[E_SHEET_MISSING]")
    assert "Fix: " in p["warnings"][0]["text"]


def test_detail_plan_missing_reference_has_code():
    p = dv.compute_detail_plan(read_fixture(), 100, 999, [one_detail()])
    assert p["blocked"]
    assert [e["code"] for e in p["errors"]] == ["E_REFERENCE_MISSING"]
    assert p["errors"][0]["where"] == 999


def test_detail_plan_missing_source_has_code():
    p = dv.compute_detail_plan(read_fixture(), 100, 1, [one_detail(source_view_id=999)])
    assert p["blocked"]
    assert [e["code"] for e in p["errors"]] == ["E_SOURCE_MISSING"]


def test_detail_plan_unknown_method_has_code():
    p = dv.compute_detail_plan(read_fixture(), 100, 1, [one_detail(method="copy")])
    assert p["blocked"]
    assert [e["code"] for e in p["errors"]] == ["E_COPY_METHOD_UNKNOWN"]
    assert p["errors"][0]["where"] == "X"


def test_detail_plan_non_integer_number_is_a_warning_not_a_block():
    read = read_fixture()
    read["sheets"][0]["viewports"].append(
        {"id": 6, "view_id": 16, "view_name": "Odd",
         "detail_number": "A301", "viewport_type_id": 900,
         "label_offset": [0.01, 0.01], "label_line_length": 0.81,
         "box_center": [9.0, 2.0, 0.0]})
    p = dv.compute_detail_plan(read, 100, 1, [one_detail()])
    assert not p["blocked"]
    assert [e["code"] for e in p["errors"]] == ["E_DETAIL_NUMBER_NOT_INTEGER"]
    assert p["errors"][0]["severity"] == "warning"
    assert p["warnings"][0]["blocking"] is False


def test_load_read_result_raises_structured_error():
    try:
        dv.load_read_result({})
    except rerr.RecipeError as e:
        assert e.error["code"] == "E_READ_MISSING"
        return
    raise AssertionError("a read with no sheets must fail")


# --- call site 2: material-colors request check ---------------------------


def test_material_validate_errors_are_structured():
    _items, errs = mc.validate_request({"kind": "other", "items": []}, BASE)
    assert [e["code"] for e in errs] == ["E_REQUEST_KIND"]
    _items, errs = mc.validate_request(mreq([]), BASE)
    assert [e["code"] for e in errs] == ["E_REQUEST_EMPTY"]
    _items, errs = mc.validate_request(mreq([{"id": 99, "shading": [1, 2, 3]}]), BASE)
    assert errs[0]["code"] == "E_MATERIAL_NOT_FOUND"
    assert errs[0]["where"] == 99
    assert errs[0]["fix"]
    _items, errs = mc.validate_request(mreq([{"id": 1, "shading": [300, 0, 0]}]), BASE)
    assert errs[0]["code"] == "E_MATERIAL_BAD_RGB"
    _items, errs = mc.validate_request(mreq([{"id": 1, "shading": [210, 180, 140]}]), BASE)
    assert errs[0]["code"] == "E_MATERIAL_NO_CHANGE"
    assert "changes nothing" in errs[0]["message"]
    _items, errs = mc.validate_request(
        mreq([{"id": 1, "shading": [1, 2, 3]}, {"id": 1, "shading": [4, 5, 6]}]), BASE)
    assert errs[0]["code"] == "E_MATERIAL_DUPLICATE"
    _items, errs = mc.validate_request(mreq([{"shading": [1, 2, 3]}]), BASE)
    assert errs[0]["code"] == "E_MATERIAL_NO_ID"


def test_material_compute_preview_rejects_with_code_and_fix():
    try:
        mc.compute_preview(mreq([{"id": 99, "shading": [1, 2, 3]}]), BASE)
    except ValueError as e:
        assert "[E_MATERIAL_NOT_FOUND]" in str(e)
        assert "Fix: " in str(e)
        return
    raise AssertionError("an unknown material must fail")


# --- call site 3: run "failures" ------------------------------------------


def test_from_failure_names_the_known_reload_latest_fix():
    err = rerr.from_failure(
        {"severity": "Error",
         "description": "You now own the element, but your file is out of date. "
                        "You must Reload Latest before editing the element."})
    assert err["code"] == "E_REVIT_FAILURE"
    assert err["severity"] == "error"
    assert "Reload Latest" in err["message"]
    assert err["fix"] and "Reload Latest" in err["fix"]
    assert err["text"] == err["message"]


def test_from_failure_unknown_text_has_no_fix():
    err = rerr.from_failure({"severity": "Error", "description": "boom"})
    assert err["code"] == "E_REVIT_FAILURE"
    assert err["fix"] is None


def test_failure_errors_returns_the_shared_shape():
    run = {"status": "ok", "decision": "committed", "failures": [
        {"severity": "Warning", "description": "Highlighted walls overlap."},
        {"severity": "Error", "description": "You now own the element, but your file is out of "
                                             "date. You must Reload Latest before editing."}]}
    found = checks.failure_errors(run)
    assert len(found) == 1
    assert found[0]["code"] == "E_REVIT_FAILURE"
    assert "Reload Latest" in found[0]["text"]
    assert found[0]["fix"] and "Reload Latest" in found[0]["fix"]
    assert checks.failure_errors(
        {"failures": [{"severity": "warning", "description": "x"}]}) == []


if __name__ == "__main__":
    import pytest
    sys.exit(pytest.main([__file__, "-q"]))
