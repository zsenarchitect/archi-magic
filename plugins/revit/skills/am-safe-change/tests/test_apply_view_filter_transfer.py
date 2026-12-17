"""Tests for scripts/apply_view_filter_transfer.py (issue #142) with a fake Revit.

The fake model is the one from test_view_filter_graphics.py.

Run: python -m pytest plugins/revit/skills/am-safe-change/tests/test_apply_view_filter_transfer.py -q
"""
from types import SimpleNamespace as NS
import runpy
import sys

import pytest

from test_view_filter_graphics import MockId, SCRIPTS, probe_fixture, reader  # noqa: F401


@pytest.fixture
def applier(reader, monkeypatch):  # noqa: F811
    native, document, request, baseline, args, changes = probe_fixture(reader, monkeypatch)
    document.Application.DocumentChanged += lambda *_: None  # the fake commit calls a handler
    monkeypatch.setitem(sys.modules, "probe_view_filter_transfer", NS(**native))
    module = runpy.run_path(str(SCRIPTS / "apply_view_filter_transfer.py"))
    return NS(mod=module, native=native, document=document, request=request, baseline=baseline,
              args=dict(args, mode="apply"), changes=changes)


def test_apply_writes_the_preview_stack_and_keeps_it(applier):
    result = applier.mod["main"](applier.document, applier.args)
    assert result["status"] == "applied", result
    assert result["changed_view_ids"] == ["41", "42", "43"]
    plan = applier.args["plan"]
    assert result["filter_stacks"]["41"] == plan["steps"][0]["after"]
    observed = applier.native["read_snapshot"](applier.document, applier.request)
    assert observed["views"]["41"]["filters"] == plan["steps"][0]["after"]
    kept = applier.mod["main"](applier.document, {"mode": "verify", "plan": plan})
    assert kept["status"] == "verified"
    assert kept["views_checked"] == 3


def test_second_run_has_nothing_left_to_do(applier):
    applier.mod["main"](applier.document, applier.args)
    request = applier.request
    fresh = applier.native["read_snapshot"](applier.document, request)
    from view_filter_transfer_preview import compute
    plan, display = compute(fresh)
    assert plan["steps"] == []
    again = applier.mod["main"](applier.document, {"plan": plan, "preview": display})
    assert again["status"] == "no_changes"


def test_verify_before_apply_reports_the_difference(applier):
    with pytest.raises(ValueError, match="differs from the plan after Keep"):
        applier.mod["main"](applier.document, {"mode": "verify", "plan": applier.args["plan"]})


def test_stale_model_stops_before_any_write(applier):
    target = applier.document.elements[41]
    target.SetIsFilterEnabled(MockId(10), False)
    target.SetIsFilterEnabled(MockId(20), True)
    with pytest.raises(ValueError):
        applier.mod["main"](applier.document, applier.args)
    assert applier.changes == []


def test_wrong_view_uid_stops_before_any_write(applier):
    applier.document.elements[42].UniqueId = "other"
    with pytest.raises(ValueError, match="no longer matches"):
        applier.mod["main"](applier.document, applier.args)
    assert applier.changes == []


def test_a_failed_write_rolls_everything_back(reader, monkeypatch):  # noqa: F811
    native, document, request, baseline, args, changes = probe_fixture(reader, monkeypatch, "setter")
    document.Application.DocumentChanged += lambda *_: None
    monkeypatch.setitem(sys.modules, "probe_view_filter_transfer", NS(**native))
    module = runpy.run_path(str(SCRIPTS / "apply_view_filter_transfer.py"))
    result = module["main"](document, args)
    assert result["status"] == "stopped" and result["rolled_back"] is True
    assert native["read_snapshot"](document, request) == baseline


def test_a_result_that_differs_from_the_preview_rolls_back(applier, monkeypatch):
    real = applier.native["set_filters"]

    def wrong(document, source, step):
        real(document, source, step)
        applier.document.elements[41].SetIsFilterEnabled(MockId(20), False)
        applier.document.elements[41].SetIsFilterEnabled(MockId(10), True)

    native = dict(applier.native, set_filters=wrong)
    monkeypatch.setitem(sys.modules, "probe_view_filter_transfer", NS(**native))
    module = runpy.run_path(str(SCRIPTS / "apply_view_filter_transfer.py"))
    result = module["main"](applier.document, applier.args)
    assert result["status"] == "stopped" and result["rolled_back"] is True
    assert applier.native["read_snapshot"](applier.document, applier.request) == applier.baseline


def test_bad_flag_and_mode_are_refused(applier):
    with pytest.raises(ValueError):
        applier.mod["main"](applier.document, dict(applier.args, allow_borrowing="yes"))
    with pytest.raises(ValueError):
        applier.mod["main"](applier.document, {"mode": "other"})
