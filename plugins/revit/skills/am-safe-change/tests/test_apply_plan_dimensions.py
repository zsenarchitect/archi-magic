"""Tests for scripts/apply_plan_dimensions.py (issue #146) with a fake Revit.

The fake model is the one from test_read_plan_dimensions.py.

Run: python -m pytest plugins/revit/skills/am-safe-change/tests/test_apply_plan_dimensions.py -q
"""
import json
from pathlib import Path
import runpy
import subprocess
import sys
from types import SimpleNamespace as NS

import pytest

from test_read_plan_dimensions import SCRIPTS, probe, read, row, runtime  # noqa: F401
from plan_dimension_preview import apply_plan, probe_plan


@pytest.fixture
def applier(probe, runtime, monkeypatch):  # noqa: F811
    run, document, trial, behavior, log = probe
    _, _, view, _, _ = runtime
    api = sys.modules["pyrevit.api"].DB
    base = api.TransactionGroup

    class Group(base):
        def Assimilate(self):
            self.state = api.TransactionStatus.Committed
            return self.state

    api.TransactionGroup = Group
    api.WorksharingUtils = NS(GetCheckoutStatus=lambda doc, item: "OwnedByCurrentUser",
                              GetModelUpdatesStatus=lambda doc, item: "CurrentWithCentral")
    for name in ("probe_plan_dimensions", "read_plan_dimensions", "apply_plan_dimensions"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.syspath_prepend(str(SCRIPTS))
    ui = NS(Document=document, ActiveView=view)

    def call(**args):
        scope = runpy.run_path(str(SCRIPTS / "apply_plan_dimensions.py"))
        return scope["main"](document, ui, args)

    rows = [row("grid", ["10", "11", "12"]),
            row("overall", ["20", "21"], faces=[{"side": "interior"}, {"side": "exterior"}])]
    return NS(run=run, document=document, behavior=behavior, log=log, call=call, rows=rows,
              baseline=read(run, *rows), plan=apply_plan(read(run, *rows)))


def test_apply_adds_the_strings_keeps_them_and_a_rerun_adds_nothing(applier):
    result = applier.call(plan=applier.plan)
    assert result["status"] == "applied", result
    assert result["dimension_ids"] == ["100", "101"]
    assert set(result["dimensions"]) == {"grid", "overall"}
    assert {name: item["segments_ft"] for name, item in result["measurements"].items()} == {
        "grid": [3, 4], "overall": [7]}
    assert applier.log == [("commit", [100, 101])]
    assert applier.call(mode="verify", plan=applier.plan)["status"] == "verified"
    again = applier.call(plan=applier.plan)
    assert again["status"] == "no_changes"
    assert applier.log == [("commit", [100, 101])]


def test_verify_before_apply_names_the_missing_strings(applier):
    result = applier.call(mode="verify", plan=applier.plan)
    assert result["status"] == "stopped"
    assert "grid, overall" in result["message"]


@pytest.mark.parametrize("fault", ["wrong_value", "late_failure"])
def test_a_wrong_value_or_a_late_failure_rolls_everything_back(applier, fault):
    setattr(applier.behavior, fault, True)
    result = applier.call(plan=applier.plan)
    assert result["status"] == "stopped" and result["rolled_back"] is True, result
    assert applier.run(requests=applier.rows) is not None
    assert read(applier.run, *applier.rows) == applier.baseline
    assert not [i for i in applier.document.elements if i >= 100]


def test_a_changed_source_stops_before_any_transaction(applier):
    applier.document.elements[10].hidden = True
    result = applier.call(plan=applier.plan)
    assert result["status"] == "stopped"
    assert applier.log == []


def test_a_failed_rollback_is_reported_as_unresolved(applier):
    applier.behavior.wrong_value = True
    applier.behavior.failed_rollback = True
    result = applier.call(plan=applier.plan)
    assert result["status"] == "transaction_unresolved"


def test_wrong_plan_kind_and_flags_are_refused(applier):
    assert applier.call(plan=probe_plan(read(applier.run, *applier.rows)))["status"] == "stopped"
    assert "allow_borrowing" in applier.call(plan=applier.plan, allow_borrowing="yes")["message"]
    assert applier.call(mode="other", plan=applier.plan)["status"] == "stopped"
    assert applier.log == []


def test_workshared_view_needs_borrowing_approval(applier):
    applier.document.IsWorkshared = True
    api = sys.modules["pyrevit.api"].DB
    api.WorksharingUtils = NS(GetCheckoutStatus=lambda doc, item: "OwnedByOtherUser",
                              GetModelUpdatesStatus=lambda doc, item: "CurrentWithCentral")
    assert "borrowed" in applier.call(plan=applier.plan)["message"]
    api.WorksharingUtils = NS(GetCheckoutStatus=lambda doc, item: "NotOwned",
                              GetModelUpdatesStatus=lambda doc, item: "CurrentWithCentral")
    assert "not owned by you" in applier.call(plan=applier.plan)["message"]
    assert applier.log == []
    assert applier.call(plan=applier.plan, allow_borrowing=True)["status"] == "applied"


def test_cli_writes_the_apply_plan(applier, tmp_path):
    path = tmp_path / "snapshot.json"
    path.write_text(json.dumps(read(applier.run, *applier.rows)))
    done = subprocess.run([sys.executable, str(SCRIPTS / "plan_dimension_preview.py"), str(path), "--apply-plan"],
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == applier.plan
    both = subprocess.run([sys.executable, str(SCRIPTS / "plan_dimension_preview.py"), str(path),
                           "--apply-plan", "--probe-plan"], capture_output=True, text=True)
    assert both.returncode != 0
